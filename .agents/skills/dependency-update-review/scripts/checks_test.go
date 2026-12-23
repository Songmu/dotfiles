package main

import (
	"reflect"
	"sort"
	"strings"
	"testing"
)

func TestScanAddedLines(t *testing.T) {
	blob := strings.Repeat("aB3", 70)
	diff := strings.Join([]string{
		"diff --git a/a.js b/a.js",
		"--- a/a.js",
		"+++ b/a.js",
		"@@ -0,0 +1,4 @@",
		"+\ufeffbom on the first line is fine",
		"++ counter;",
		"+if (isAdmin) { \u202e } \u2066 // still scanned after a line starting with ++",
		"+\ufeffbom on a later line",
		"@@ -9,0 +10 @@",
		"+x = " + strings.Repeat("1+", 300) + "1",
		`diff --git "a/\346\227\245.txt" "b/\346\227\245.txt"`,
		`+++ "b/\346\227\245.txt"`,
		"@@ -1 +1 @@",
		`+data = "` + blob + `"`,
		"diff --git a/a b.txt b/a b.txt",
		"+++ b/a b.txt\t",
		"@@ -0,0 +1 @@",
		"+zero\u200bwidth",
		"diff --git a/gone.txt b/gone.txt",
		"+++ /dev/null",
		"@@ -1 +0,0 @@",
		"-\u202e removed lines are not scanned",
	}, "\n")
	got := scanAddedLines(diff)
	want := object{
		"invisible_characters": []object{
			{"file": "a b.txt", "characters": map[string]int{"ZERO WIDTH SPACE": 1}},
			{"file": "a.js", "characters": map[string]int{
				"RIGHT-TO-LEFT OVERRIDE": 1, "LEFT-TO-RIGHT ISOLATE": 1, "ZERO WIDTH NO-BREAK SPACE": 1}},
		},
		"long_lines":    []object{{"file": "a.js", "lines": 1, "max_length": 605}},
		"encoded_blobs": []object{{"file": "日.txt", "count": 1}},
	}
	if !reflect.DeepEqual(got, want) {
		t.Errorf("scanAddedLines() =\n%v\nwant\n%v", got, want)
	}
}

func TestMutableReference(t *testing.T) {
	for value, want := range map[string]bool{
		"actions/checkout@v4": true,
		"actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1": false,
		"./local":                       false,
		"Dockerfile":                    false,
		"docker://alpine:latest":        true,
		"docker://alpine@sha256:abcdef": false,
	} {
		if got := mutableReference(value); got != want {
			t.Errorf("mutableReference(%q) = %v, want %v", value, got, want)
		}
	}
}

func TestActionMetadata(t *testing.T) {
	data := []byte(`
runs:
  using: composite
  steps:
    - run: echo hi
    - uses: actions/checkout@v4
    - uses: docker://alpine@sha256:abcdef
`)
	want := object{
		"using": "composite",
		"image": nil,
		"uses": []object{
			{"uses": "actions/checkout@v4", "mutable": true},
			{"uses": "docker://alpine@sha256:abcdef", "mutable": false},
		},
	}
	if got := actionMetadata(data); !reflect.DeepEqual(got, want) {
		t.Errorf("actionMetadata() = %v, want %v", got, want)
	}
}

// newUpstream creates an upstream repository with a branch and a tag that are
// both named v1 but point to different commits, and a blobless bare clone of it.
func newUpstream(t *testing.T) (clone repo, branch, tag string) {
	t.Helper()
	dir := t.TempDir()
	up := dir + "/up"
	sh := func(args ...string) string {
		t.Helper()
		out, err := run("git", append([]string{"-C", up, "-c", "user.name=t", "-c", "user.email=t@example.com",
			"-c", "commit.gpgSign=false", "-c", "tag.gpgSign=false"}, args...)...)
		if err != nil {
			t.Fatal(err)
		}
		return strings.TrimSpace(out)
	}
	if _, err := run("git", "init", "-q", "-b", "main", up); err != nil {
		t.Fatal(err)
	}
	sh("commit", "-q", "--allow-empty", "-m", "one")
	tag = sh("rev-parse", "HEAD")
	sh("tag", "-a", "v1", "-m", "v1")
	sh("commit", "-q", "--allow-empty", "-m", "two")
	branch = sh("rev-parse", "HEAD")
	sh("branch", "v1")
	clone = repo(dir + "/clone.git")
	if _, err := run("git", "clone", "-q", "--bare", "--filter=blob:none", "file://"+up, string(clone)); err != nil {
		t.Fatal(err)
	}
	return clone, branch, tag
}

func TestTrackedRef(t *testing.T) {
	clone, branch, tag := newUpstream(t)
	for ref, want := range map[string][2]string{
		"v1":            {"tag", tag},
		"refs/heads/v1": {"branch", branch},
		"refs/tags/v1":  {"tag", tag},
		"main":          {"branch", branch},
		"missing":       {"", ""},
	} {
		kind, commit, info := trackedRef(clone, ref)
		if kind != want[0] || commit != want[1] {
			t.Errorf("trackedRef(%q) = %q %q, want %q %q", ref, kind, commit, want[0], want[1])
		}
		if _, ambiguous := info["ambiguous"]; ambiguous != (ref == "v1") {
			t.Errorf("trackedRef(%q) ambiguous = %v", ref, ambiguous)
		}
	}
}

func TestTrackedRefRecordsLookupErrors(t *testing.T) {
	clone, _, _ := newUpstream(t)
	clone.out("remote", "set-url", "origin", "file:///nonexistent")
	if kind, _, info := trackedRef(clone, "v1"); kind != "" || info["errors"] == nil {
		t.Errorf("trackedRef() = %q, %v; want no kind and errors", kind, info)
	}
}

func TestTagsInRange(t *testing.T) {
	up := t.TempDir()
	sh := func(args ...string) string {
		t.Helper()
		out, err := run("git", append([]string{"-C", up, "-c", "user.name=t", "-c", "user.email=t@example.com",
			"-c", "commit.gpgSign=false", "-c", "tag.gpgSign=false"}, args...)...)
		if err != nil {
			t.Fatal(err)
		}
		return strings.TrimSpace(out)
	}
	sh("init", "-q", "-b", "main")
	commit := func(msg string, tags ...string) string {
		sh("commit", "-q", "--allow-empty", "-m", msg)
		for _, tag := range tags {
			sh("tag", "-a", tag, "-m", tag)
		}
		return sh("rev-parse", "HEAD")
	}
	a := commit("a", "v0")
	b := commit("b", "v1")
	c := commit("c", "v2", "v2.0")
	clone := repo(up + "/.git")
	for _, tc := range []struct {
		old, new string
		want     []string
	}{
		{a, c, []string{"v1", "v2", "v2.0"}},
		{b, c, []string{"v2", "v2.0"}},
		{c, a, []string{}},
		{"", b, []string{"v1"}},
	} {
		got, err := tagsInRange(clone, tc.old, tc.new)
		sort.Strings(got)
		if err != nil || !reflect.DeepEqual(got, tc.want) {
			t.Errorf("tagsInRange(%.7s, %.7s) = %v, %v; want %v", tc.old, tc.new, got, err, tc.want)
		}
	}
}

func TestResolveIgnoresStaleFetchHead(t *testing.T) {
	clone, branch, _ := newUpstream(t)
	if got, err := resolve(clone, branch); err != nil || got != branch {
		t.Fatalf("resolve(%s) = %q, %v", branch, got, err)
	}
	clone.out("fetch", "--quiet", "origin", branch) // leave FETCH_HEAD pointing at an existing commit
	if got, err := resolve(clone, "no-such-ref"); err == nil {
		t.Errorf("resolve(no-such-ref) = %q, want an error", got)
	}
}
