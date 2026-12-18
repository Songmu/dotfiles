package main

import (
	"encoding/json"
	"fmt"
	"path"
	"reflect"
	"regexp"
	"sort"
	"strings"
	"unicode/utf8"

	"github.com/goccy/go-yaml"
)

var invisible = []struct {
	char rune
	name string
}{
	{'\u200b', "ZERO WIDTH SPACE"}, {'\u200c', "ZERO WIDTH NON-JOINER"}, {'\u200d', "ZERO WIDTH JOINER"},
	{'\u2060', "WORD JOINER"}, {'\ufeff', "ZERO WIDTH NO-BREAK SPACE"},
	{'\u202a', "LEFT-TO-RIGHT EMBEDDING"}, {'\u202b', "RIGHT-TO-LEFT EMBEDDING"}, {'\u202c', "POP DIRECTIONAL FORMATTING"},
	{'\u202d', "LEFT-TO-RIGHT OVERRIDE"}, {'\u202e', "RIGHT-TO-LEFT OVERRIDE"}, {'\u2066', "LEFT-TO-RIGHT ISOLATE"},
	{'\u2067', "RIGHT-TO-LEFT ISOLATE"}, {'\u2068', "FIRST STRONG ISOLATE"}, {'\u2069', "POP DIRECTIONAL ISOLATE"},
}

const longLine = 500

var (
	encodedBlob    = regexp.MustCompile(`[A-Za-z0-9+/_-]{200,}={0,2}`)
	hasLower       = regexp.MustCompile(`[a-z]`)
	hasUpper       = regexp.MustCompile(`[A-Z]`)
	hasDigit       = regexp.MustCompile(`[0-9]`)
	releaseFile    = regexp.MustCompile(`(?i)(^|/)(release|publish)[^/]*$`)
	installScripts = []string{"preinstall", "install", "postinstall", "prepare", "prepublish"}
)

// opaqueChanges reports changes that are hard to review by reading a diff,
// across all files including generated ones.
func opaqueChanges(clone repo, oldRev, newRev string) (object, error) {
	numstat, err := clone.git("diff", "--numstat", oldRev, newRev)
	if err != nil {
		return nil, err
	}
	binary := []string{}
	for _, line := range strings.Split(numstat, "\n") {
		if f := strings.SplitN(line, "\t", 3); len(f) == 3 && f[0] == "-" && f[1] == "-" {
			binary = append(binary, f[2])
		}
	}
	diff, err := clone.git("diff", "--no-ext-diff", "--no-textconv", "-U0", oldRev, newRev)
	if err != nil {
		return nil, err
	}
	result := scanAddedLines(diff)
	result["binary_files"] = binary
	return result, nil
}

type lineStats struct {
	invisible map[string]int
	long, max int
	encoded   int
}

func scanAddedLines(diff string) object {
	stats := map[string]*lineStats{}
	file := ""
	for _, line := range strings.Split(diff, "\n") {
		if strings.HasPrefix(line, "+++ ") {
			file = strings.TrimPrefix(line, "+++ b/")
			if file == line {
				file = "" // /dev/null
			}
			continue
		}
		if file == "" || !strings.HasPrefix(line, "+") {
			continue
		}
		added := line[1:]
		st := stats[file]
		if st == nil {
			st = &lineStats{invisible: map[string]int{}}
			stats[file] = st
		}
		for _, c := range invisible {
			n := strings.Count(added, string(c.char))
			if c.char == '\ufeff' && strings.HasPrefix(added, "\ufeff") {
				n-- // a byte order mark at the start of a file is common
			}
			if n > 0 {
				st.invisible[c.name] += n
			}
		}
		if n := utf8.RuneCountInString(added); n > longLine {
			st.long++
			st.max = max(st.max, n)
		}
		for _, b := range encodedBlob.FindAllString(added, -1) {
			if hasLower.MatchString(b) && hasUpper.MatchString(b) && hasDigit.MatchString(b) {
				st.encoded++
			}
		}
	}
	files := make([]string, 0, len(stats))
	for f := range stats {
		files = append(files, f)
	}
	sort.Strings(files)
	invisibleChars, longLines, encoded := []object{}, []object{}, []object{}
	for _, f := range files {
		st := stats[f]
		if len(st.invisible) > 0 {
			invisibleChars = append(invisibleChars, object{"file": f, "characters": st.invisible})
		}
		if st.long > 0 {
			longLines = append(longLines, object{"file": f, "lines": st.long, "max_length": st.max})
		}
		if st.encoded > 0 {
			encoded = append(encoded, object{"file": f, "count": st.encoded})
		}
	}
	return object{"invisible_characters": invisibleChars, "long_lines": longLines, "encoded_blobs": encoded}
}

func show(clone repo, rev, file string) []byte {
	if rev == "" {
		return nil
	}
	out, err := clone.git("show", rev+":"+file)
	if err != nil {
		return nil
	}
	return []byte(out)
}

// mutableReference reports whether an action or image reference can change
// without the pin changing.
func mutableReference(value string) bool {
	if strings.HasPrefix(value, "./") || value == "Dockerfile" || strings.HasSuffix(value, "/Dockerfile") {
		return false
	}
	if strings.HasPrefix(value, "docker://") {
		return !strings.Contains(value, "@sha256:")
	}
	_, ref, found := strings.Cut(value, "@")
	return !found || !fullSHA.MatchString(ref)
}

func actionMetadata(data []byte) any {
	if data == nil {
		return nil
	}
	var action struct {
		Runs struct {
			Using string `yaml:"using"`
			Image string `yaml:"image"`
			Steps []struct {
				Uses string `yaml:"uses"`
			} `yaml:"steps"`
		} `yaml:"runs"`
	}
	if err := yaml.Unmarshal(data, &action); err != nil {
		return object{"error": fmt.Sprintf("cannot parse action metadata: %v", err)}
	}
	uses := []object{}
	for _, s := range action.Runs.Steps {
		if s.Uses != "" {
			uses = append(uses, object{"uses": s.Uses, "mutable": mutableReference(s.Uses)})
		}
	}
	meta := object{"using": nullable(action.Runs.Using), "image": nullable(action.Runs.Image), "uses": uses}
	if action.Runs.Image != "" {
		meta["image_mutable"] = mutableReference(action.Runs.Image)
	}
	return meta
}

func packageInstallScripts(data []byte) any {
	if data == nil {
		return nil
	}
	var pkg struct {
		Scripts map[string]any `json:"scripts"`
	}
	if err := json.Unmarshal(data, &pkg); err != nil {
		return object{"error": "cannot parse package.json"}
	}
	found := object{}
	for _, k := range installScripts {
		if v, ok := pkg.Scripts[k]; ok {
			found[k] = v
		}
	}
	return found
}

func isEmpty(v any) bool {
	if v == nil {
		return true
	}
	o, ok := v.(object)
	return ok && len(o) == 0
}

// indirectDependencies records action metadata and package install scripts at
// both commits, for files that exist at the new commit.
func indirectDependencies(clone repo, oldRev, newRev string) (object, error) {
	names, err := clone.git("ls-tree", "-r", "--name-only", newRev)
	if err != nil {
		return nil, err
	}
	actions, scripts := []object{}, []object{}
	for _, name := range strings.Split(strings.TrimSpace(names), "\n") {
		if name == "" || strings.Contains(name, "node_modules/") {
			continue
		}
		switch path.Base(name) {
		case "action.yml", "action.yaml":
			old, new := actionMetadata(show(clone, oldRev, name)), actionMetadata(show(clone, newRev, name))
			actions = append(actions, object{"file": name, "old": old, "new": new, "changed": !reflect.DeepEqual(old, new)})
		case "package.json":
			old, new := packageInstallScripts(show(clone, oldRev, name)), packageInstallScripts(show(clone, newRev, name))
			if !isEmpty(old) || !isEmpty(new) {
				scripts = append(scripts, object{"file": name, "old": old, "new": new, "changed": !reflect.DeepEqual(old, new)})
			}
		}
	}
	return object{"actions": actions, "install_scripts": scripts}, nil
}

func releasePipelineChanges(nameOnly string) []string {
	files := []string{}
	for _, f := range strings.Split(strings.TrimSpace(nameOnly), "\n") {
		switch base := path.Base(f); {
		case f == "":
		case strings.HasPrefix(f, ".github/"), strings.HasPrefix(f, ".goreleaser"), releaseFile.MatchString(f),
			base == "Makefile", base == "Dockerfile", base == "action.yml", base == "action.yaml":
			files = append(files, f)
		}
	}
	return files
}

func freshness(owner, name string, clone repo, newRev, ref, refKind string) object {
	info := object{"new_commit_committed_at": nullable(strings.TrimSpace(clone.out("show", "-s", "--format=%cI", newRev)))}
	if ref == "" || refKind != "tag" {
		return info
	}
	info["tag_created_at"] = nullable(strings.TrimSpace(clone.out("for-each-ref", "--format=%(creatordate:iso-strict)", "refs/tags/"+ref)))
	var release struct {
		PublishedAt string `json:"published_at"`
		Author      *struct {
			Login string `json:"login"`
		} `json:"author"`
		Prerelease bool   `json:"prerelease"`
		HTMLURL    string `json:"html_url"`
	}
	if ghAPI(fmt.Sprintf("repos/%s/%s/releases/tags/%s", owner, name, ref), &release) == "" {
		var author string
		if release.Author != nil {
			author = release.Author.Login
		}
		info["release"] = object{"published_at": nullable(release.PublishedAt), "author": nullable(author),
			"prerelease": release.Prerelease, "html_url": release.HTMLURL}
	}
	return info
}

type advisory struct {
	GHSAID          string `json:"ghsa_id"`
	Severity        string `json:"severity"`
	Summary         string `json:"summary"`
	PublishedAt     string `json:"published_at"`
	HTMLURL         string `json:"html_url"`
	Vulnerabilities []struct {
		VulnerableVersionRange any `json:"vulnerable_version_range"`
		PatchedVersions        any `json:"patched_versions"`
	} `json:"vulnerabilities"`
}

// advisories lists the repository's published security advisories and, for
// actions, the reviewed GitHub advisories.
func advisories(owner, name string, isAction bool) object {
	paths := [][2]string{{"repository", fmt.Sprintf("repos/%s/%s/security-advisories?state=published&per_page=100", owner, name)}}
	if isAction {
		paths = append(paths, [2]string{"github", fmt.Sprintf("advisories?ecosystem=actions&affects=%s/%s&per_page=100", owner, name)})
	}
	items := []object{}
	index := map[string]int{}
	errs := object{}
	for _, p := range paths {
		var list []advisory
		if msg := ghAPI(p[1], &list); msg != "" {
			errs[p[0]] = msg
			continue
		}
		for _, a := range list {
			vulns := []object{}
			for _, v := range a.Vulnerabilities {
				vulns = append(vulns, object{"vulnerable_version_range": v.VulnerableVersionRange, "patched_versions": v.PatchedVersions})
			}
			item := object{"source": p[0], "ghsa_id": a.GHSAID, "severity": a.Severity, "summary": a.Summary,
				"published_at": a.PublishedAt, "html_url": a.HTMLURL, "vulnerabilities": vulns}
			if i, ok := index[a.GHSAID]; ok {
				items[i] = item
			} else {
				index[a.GHSAID] = len(items)
				items = append(items, item)
			}
		}
	}
	result := object{"items": items}
	if len(errs) > 0 {
		result["errors"] = errs
	}
	return result
}
