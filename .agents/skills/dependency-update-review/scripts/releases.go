package main

import (
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"strings"
)

const maxReleases = 20

// tagsInRange lists the tags that the update brings in, newest first: tags
// reachable from newRev but not from oldRev, or the tags at newRev when there
// is no old commit.
func tagsInRange(clone repo, oldRev, newRev string) ([]string, error) {
	args := []string{"for-each-ref", "--sort=-creatordate", "--format=%(refname:lstrip=2)"}
	if oldRev == "" {
		args = append(args, "--points-at", newRev)
	} else {
		args = append(args, "--merged", newRev, "--no-merged", oldRev)
	}
	out, err := clone.git(append(args, "refs/tags")...)
	if err != nil {
		return nil, err
	}
	return append([]string{}, strings.Fields(out)...), nil
}

// releaseNotes writes the GitHub release notes of the tags in the range to
// release-notes.md and returns their metadata.
func releaseNotes(clone repo, owner, name, oldRev, newRev, outDir string) object {
	tags, err := tagsInRange(clone, oldRev, newRev)
	if err != nil {
		return object{"error": err.Error()}
	}
	info := object{"tags_in_range": len(tags)}
	if len(tags) > maxReleases {
		info["omitted_tags"] = tags[maxReleases:]
		tags = tags[:maxReleases]
	}
	releases, withoutRelease, errs := []object{}, []string{}, object{}
	var notes strings.Builder
	for _, tag := range tags {
		var rel struct {
			Name        string `json:"name"`
			Body        string `json:"body"`
			PublishedAt string `json:"published_at"`
			Prerelease  bool   `json:"prerelease"`
			HTMLURL     string `json:"html_url"`
		}
		if msg := ghAPI(fmt.Sprintf("repos/%s/%s/releases/tags/%s", owner, name, url.PathEscape(tag)), &rel); msg != "" {
			if strings.Contains(msg, "HTTP 404") {
				withoutRelease = append(withoutRelease, tag)
			} else {
				errs[tag] = msg
			}
			continue
		}
		releases = append(releases, object{"tag": tag, "name": rel.Name, "published_at": nullable(rel.PublishedAt),
			"prerelease": rel.Prerelease, "html_url": rel.HTMLURL})
		fmt.Fprintf(&notes, "## %s: %s\n\n%s, published %s\n\n%s\n\n", tag, rel.Name, rel.HTMLURL, rel.PublishedAt,
			strings.TrimSpace(rel.Body))
	}
	info["releases"], info["tags_without_release"] = releases, withoutRelease
	if len(errs) > 0 {
		info["errors"] = errs
	}
	if notes.Len() > 0 {
		text := notes.String()
		info["bytes"], info["truncated"] = len(text), len(text) > maxDiffBytes
		if len(text) > maxDiffBytes {
			text = text[:maxDiffBytes]
		}
		if err := os.WriteFile(filepath.Join(outDir, "release-notes.md"), []byte(text), 0o644); err != nil {
			info["error"] = err.Error()
		}
	}
	return info
}
