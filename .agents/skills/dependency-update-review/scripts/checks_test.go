package main

import (
	"reflect"
	"strings"
	"testing"
)

func TestScanAddedLines(t *testing.T) {
	blob := strings.Repeat("aB3", 70)
	diff := strings.Join([]string{
		"+++ b/a.js",
		"+if (isAdmin) { \u202e } \u2066 // ok",
		"+\ufeffbom at the start is fine",
		"+x = " + strings.Repeat("1+", 300) + "1",
		"+++ b/blob.txt",
		`+data = "` + blob + `"`,
		"+++ /dev/null",
		"+\u202e ignored in deleted files",
	}, "\n")
	got := scanAddedLines(diff)
	want := object{
		"invisible_characters": []object{{"file": "a.js", "characters": map[string]int{"RIGHT-TO-LEFT OVERRIDE": 1, "LEFT-TO-RIGHT ISOLATE": 1}}},
		"long_lines":           []object{{"file": "a.js", "lines": 1, "max_length": 605}},
		"encoded_blobs":        []object{{"file": "blob.txt", "count": 1}},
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
