package main

import (
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
)

const (
	maxDiffBytes      = 512 * 1024
	maxCompareCommits = 250
	historySample     = 20
)

// Build output and vendored lockfiles are summarized instead of diffed in full.
var generated = []string{
	"dist/**", "**/dist/**", "node_modules/**", "**/*.map",
	"**/package-lock.json", "**/yarn.lock", "**/pnpm-lock.yaml",
}

var fullSHA = regexp.MustCompile(`^[0-9a-f]{40}$`)

type object = map[string]any

func runCollect(args []string) error {
	fs := flag.NewFlagSet("collect", flag.ContinueOnError)
	fs.SetOutput(io.Discard)
	ref := fs.String("ref", "", "branch or release tag that the pin tracks")
	outDir := fs.String("out", "", "output directory; a new temporary directory by default")
	if err := fs.Parse(args); err != nil || fs.NArg() != 3 {
		return errors.New("usage: collect [--ref REF] [--out DIR] OWNER/REPO OLD NEW")
	}
	repository, old, new := fs.Arg(0), fs.Arg(1), fs.Arg(2)
	owner, name, found := strings.Cut(repository, "/")
	if !found || owner == "" || name == "" || strings.Contains(name, "/") {
		return fmt.Errorf("invalid repository: %s", repository)
	}

	workdir, err := os.MkdirTemp("", "upstream-context-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(workdir)
	clone := repo(filepath.Join(workdir, owner+"__"+name+".git"))
	if _, err := run("git", "clone", "--quiet", "--bare", "--filter=blob:none",
		"https://github.com/"+owner+"/"+name+".git", string(clone)); err != nil {
		return err
	}
	var oldRev string
	if old != "-" {
		if oldRev, err = resolve(clone, old); err != nil {
			return err
		}
	}
	newRev, err := resolve(clone, new)
	if err != nil {
		return err
	}
	byName := []string{}
	for _, in := range [][2]string{{"old", old}, {"new", new}} {
		if in[1] != "-" && !fullSHA.MatchString(in[1]) {
			byName = append(byName, in[0])
		}
	}

	info := object{
		"input":            object{"repository": repository, "ref": nullable(*ref), "old": old, "new": new},
		"old_rev":          nullable(oldRev),
		"new_rev":          newRev,
		"resolved_by_name": byName,
	}
	if *outDir == "" {
		if *outDir, err = os.MkdirTemp("", "dependency-update-review-"); err != nil {
			return err
		}
	} else if err := os.MkdirAll(*outDir, 0o755); err != nil {
		return err
	}
	if *outDir, err = filepath.Abs(*outDir); err != nil {
		return err
	}
	// A reused directory must not mix earlier results with this run's.
	for _, f := range []string{"summary.json", "diff.patch", "generated.patch", "release-notes.md", "log.txt"} {
		if err := os.Remove(filepath.Join(*outDir, f)); err != nil && !os.IsNotExist(err) {
			return err
		}
	}
	if err := describe(info, clone, owner, name, *ref, oldRev, newRev, *outDir); err != nil {
		return err
	}
	if err := writeJSON(filepath.Join(*outDir, "summary.json"), info); err != nil {
		return err
	}
	fmt.Println(*outDir)
	return nil
}

func resolve(clone repo, rev string) (string, error) {
	if out, err := clone.git("rev-parse", "--verify", "--quiet", rev+"^{commit}"); err == nil {
		return strings.TrimSpace(out), nil
	}
	// Only trust FETCH_HEAD when this fetch succeeded; otherwise it may still
	// hold the result of an earlier fetch.
	if _, err := clone.git("fetch", "--quiet", "origin", rev); err == nil {
		if out, err := clone.git("rev-parse", "--verify", "--quiet", "FETCH_HEAD^{commit}"); err == nil {
			return strings.TrimSpace(out), nil
		}
	}
	return "", fmt.Errorf("cannot resolve %q in the upstream repository", rev)
}

func nullable(s string) any {
	if s == "" {
		return nil
	}
	return s
}

// trackedRef finds the branch or tag that the pin follows. A fully qualified
// ref selects its kind; a short name that matches both a branch and a tag is
// reported as ambiguous and resolved to the tag, as Git and GitHub Actions do.
func trackedRef(clone repo, ref string) (kind, commit string, info object) {
	info = object{"name": nullable(ref), "kind": nil, "current_commit": nil}
	if ref == "" {
		return "", "", info
	}
	errs := []string{}
	lsRemote := func(patterns ...string) []string {
		out, err := clone.git(append([]string{"ls-remote", "origin"}, patterns...)...)
		if err != nil {
			errs = append(errs, err.Error())
		}
		return strings.Fields(out)
	}
	branchOf := func(name string) string {
		if f := lsRemote("refs/heads/" + name); len(f) > 0 {
			return f[0]
		}
		return ""
	}
	tagOf := func(name string) string {
		// The peeled commit of an annotated tag is listed after the tag object.
		f := lsRemote("refs/tags/"+name, "refs/tags/"+name+"^{}")
		if len(f) >= 2 {
			return f[len(f)-2]
		}
		return ""
	}
	var branch, tag string
	switch {
	case strings.HasPrefix(ref, "refs/heads/"):
		branch = branchOf(strings.TrimPrefix(ref, "refs/heads/"))
	case strings.HasPrefix(ref, "refs/tags/"):
		tag = tagOf(strings.TrimPrefix(ref, "refs/tags/"))
	default:
		branch, tag = branchOf(ref), tagOf(ref)
		if branch != "" && tag != "" {
			info["ambiguous"] = object{"branch": branch, "tag": tag}
		}
	}
	switch {
	case tag != "":
		kind, commit = "tag", tag
	case branch != "":
		kind, commit = "branch", branch
	}
	if commit != "" {
		clone.out("fetch", "--quiet", "origin", commit)
	}
	info["kind"], info["current_commit"] = nullable(kind), nullable(commit)
	if len(errs) > 0 {
		info["errors"] = errs
	}
	return kind, commit, info
}

// emptyTree is Git's empty tree object, used as the baseline for a new dependency.
const emptyTree = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"

func describe(info object, clone repo, owner, name, ref, oldRev, newRev, outDir string) error {
	var meta struct {
		FullName      string `json:"full_name"`
		HTMLURL       string `json:"html_url"`
		Archived      bool   `json:"archived"`
		DefaultBranch string `json:"default_branch"`
	}
	if msg := ghAPI("repos/"+owner+"/"+name, &meta); msg != "" {
		info["repository"] = object{"error": msg}
	} else {
		info["repository"] = object{
			"full_name":                  meta.FullName,
			"html_url":                   meta.HTMLURL,
			"archived":                   meta.Archived,
			"default_branch":             meta.DefaultBranch,
			"canonical_differs_from_pin": !strings.EqualFold(meta.FullName, owner+"/"+name),
		}
	}

	refKind, refHead, refInfo := trackedRef(clone, ref)
	info["tracked_ref"] = refInfo
	info["ancestry"] = object{
		"old_is_ancestor_of_new":         isAncestor(clone, oldRev, newRev),
		"old_reachable_from_tracked_ref": isAncestor(clone, oldRev, refHead),
		"new_reachable_from_tracked_ref": isAncestor(clone, newRev, refHead),
		"new_equals_tracked_ref":         newRev != "" && newRev == refHead,
	}
	info["containing_refs"] = object{"old": containingRefs(clone, oldRev), "new": containingRefs(clone, newRev)}
	info["freshness"] = freshness(owner, name, clone, newRev, ref, refKind)

	files, err := treeFiles(clone, newRev)
	if err != nil {
		return err
	}
	isAction := false
	for _, f := range files {
		if base := path.Base(f); base == "action.yml" || base == "action.yaml" {
			isAction = true
			break
		}
	}
	info["advisories"] = advisories(owner, name, isAction)
	info["release_notes"] = releaseNotes(clone, owner, name, oldRev, newRev, outDir)

	base, history := oldRev, oldRev
	var commits []object
	if oldRev == "" {
		// Without an old commit, check the new commit alone against the history before it.
		base = emptyTree
		info["baseline"] = "empty tree"
		history = strings.TrimSpace(clone.out("rev-parse", "--verify", "--quiet", newRev+"^"))
		if commits, err = commitsInRange(clone, history, "-1", newRev); err != nil {
			return err
		}
	} else if commits, err = commitsInRange(clone, oldRev, oldRev+".."+newRev); err != nil {
		return err
	}
	addVerification(commits, owner, name, oldRev, newRev, history)
	unavailable := 0
	for _, c := range commits {
		if c["verification"] == nil {
			unavailable++
		}
	}
	info["commits"] = commits
	info["verification_unavailable"] = unavailable
	info["commit_count"] = len(commits)
	if oldRev != "" {
		rng := oldRev + ".." + newRev
		info["compare_url"] = fmt.Sprintf("https://github.com/%s/%s/compare/%s...%s", owner, name, oldRev, newRev)
		if info["dates_out_of_order"], err = datesOutOfOrder(clone, rng); err != nil {
			return err
		}
		log, err := clone.git("log", "--stat", "--format=fuller", rng)
		if err != nil {
			return err
		}
		if err := os.WriteFile(filepath.Join(outDir, "log.txt"), []byte(log), 0o644); err != nil {
			return err
		}
	}

	if info["changed_files"], err = clone.git("diff", "--no-ext-diff", "--no-textconv", "--stat=200", base, newRev); err != nil {
		return err
	}
	include, exclude := []string{}, []string{}
	for _, g := range generated {
		include = append(include, ":(glob)"+g)
		exclude = append(exclude, ":(glob,exclude)"+g)
	}
	main, err := writePatch(clone, filepath.Join(outDir, "diff.patch"), base, newRev, append([]string{"."}, exclude...))
	if err != nil {
		return err
	}
	info["diff_bytes"], info["diff_truncated"] = main.bytes, main.truncated
	if gen := clone.out(append([]string{"diff", "--stat=200", base, newRev, "--"}, include...)...); gen != "" {
		info["generated_files_not_diffed"] = gen
		g, err := writePatch(clone, filepath.Join(outDir, "generated.patch"), base, newRev, include)
		if err != nil {
			return err
		}
		info["generated_diff_bytes"], info["generated_diff_truncated"] = g.bytes, g.truncated
	}

	if info["opaque_changes"], err = opaqueChanges(clone, base, newRev); err != nil {
		return err
	}
	if info["indirect_dependencies"], err = indirectDependencies(clone, oldRev, newRev, files); err != nil {
		return err
	}
	names, err := clone.git("diff", "-z", "--name-only", "--no-renames", base, newRev)
	if err != nil {
		return err
	}
	info["release_pipeline_changes"] = releasePipelineChanges(splitNUL(names))
	return nil
}

type patchSize struct {
	bytes     int
	truncated bool
}

func writePatch(clone repo, file, base, newRev string, pathspec []string) (patchSize, error) {
	diff, err := clone.git(append([]string{"diff", "--no-ext-diff", "--no-textconv", base, newRev, "--"}, pathspec...)...)
	if err != nil {
		return patchSize{}, err
	}
	size := patchSize{bytes: len(diff), truncated: len(diff) > maxDiffBytes}
	if size.truncated {
		diff = diff[:maxDiffBytes]
	}
	return size, os.WriteFile(file, []byte(diff), 0o644)
}

func treeFiles(clone repo, rev string) ([]string, error) {
	out, err := clone.git("ls-tree", "-r", "-z", "--name-only", rev)
	if err != nil {
		return nil, err
	}
	return splitNUL(out), nil
}

func splitNUL(s string) []string {
	parts := []string{}
	for _, p := range strings.Split(s, "\x00") {
		if p != "" {
			parts = append(parts, p)
		}
	}
	return parts
}

func isAncestor(clone repo, older, newer string) any {
	if older == "" || newer == "" {
		return nil
	}
	return clone.ok("merge-base", "--is-ancestor", older, newer)
}

// containingRefs lists up to five branches and tags that contain rev. GitHub
// serves commits from forks under the parent's name, so a commit that no branch
// or tag contains may not belong to the upstream repository at all.
func containingRefs(clone repo, rev string) any {
	if rev == "" {
		return nil
	}
	found := object{}
	contained := false
	for _, k := range [][2]string{{"branches", "refs/heads"}, {"tags", "refs/tags"}} {
		names := strings.Fields(clone.out("for-each-ref", "--contains", rev, "--count=5", "--format=%(refname:lstrip=2)", k[1]))
		found[k[0]] = names
		contained = contained || len(names) > 0
	}
	found["any"] = contained
	return found
}

// commitsInRange lists the commits selected by logArgs, marking authors and
// committers that appear in the history of seenBase, if any.
func commitsInRange(clone repo, seenBase string, logArgs ...string) ([]object, error) {
	seen := map[string]map[string]bool{}
	for _, field := range []string{"%ae", "%ce"} {
		seen[field] = map[string]bool{}
		if seenBase == "" {
			continue
		}
		for _, v := range strings.Split(clone.out("log", seenBase, "--format="+field), "\n") {
			seen[field][v] = true
		}
	}
	out, err := clone.git(append([]string{"log", "--format=%H%x1f%P%x1f%an%x1f%ae%x1f%aI%x1f%cn%x1f%ce%x1f%cI%x1f%s"}, logArgs...)...)
	if err != nil {
		return nil, err
	}
	commits := []object{}
	for _, line := range strings.Split(strings.TrimRight(out, "\n"), "\n") {
		if line == "" {
			continue
		}
		f := strings.SplitN(line, "\x1f", 9)
		if len(f) != 9 {
			continue
		}
		commits = append(commits, object{
			"sha": f[0], "parents": strings.Fields(f[1]), "subject": f[8],
			"author":    object{"name": f[2], "email": f[3], "date": f[4], "seen_before_old_rev": seen["%ae"][f[3]]},
			"committer": object{"name": f[5], "email": f[6], "date": f[7], "seen_before_old_rev": seen["%ce"][f[6]]},
		})
	}
	return commits, nil
}

type apiCommit struct {
	SHA    string `json:"sha"`
	Commit struct {
		Verification struct {
			Verified bool   `json:"verified"`
			Reason   string `json:"reason"`
		} `json:"verification"`
	} `json:"commit"`
	Author *struct {
		Login string `json:"login"`
	} `json:"author"`
}

// addVerification adds GitHub's signature verification to commits, from the
// compare API or, without an old commit, the API for the new commit. Unverified
// commits get the author's verification record in the history of historyBase.
func addVerification(commits []object, owner, name, oldRev, newRev, historyBase string) {
	var compare struct {
		Commits []apiCommit `json:"commits"`
	}
	var msg string
	if oldRev == "" {
		var c apiCommit
		if msg = ghAPI(fmt.Sprintf("repos/%s/%s/commits/%s", owner, name, newRev), &c); msg == "" {
			compare.Commits = []apiCommit{c}
		}
	} else {
		msg = ghAPI(fmt.Sprintf("repos/%s/%s/compare/%s...%s?per_page=%d", owner, name, oldRev, newRev, maxCompareCommits), &compare)
	}
	if len(commits) == 0 || msg != "" {
		for _, c := range commits {
			c["verification"] = nil
		}
		return
	}
	bySHA := map[string]int{}
	for i, c := range compare.Commits {
		bySHA[c.SHA] = i
	}
	histories := map[string]any{}
	for _, c := range commits {
		i, ok := bySHA[c["sha"].(string)]
		if !ok {
			c["verification"] = nil
			continue
		}
		api := compare.Commits[i]
		v := api.Commit.Verification
		c["verification"] = object{"verified": v.Verified, "reason": v.Reason}
		author := c["author"].(object)
		var login string
		if api.Author != nil {
			login = api.Author.Login
		}
		author["login"] = nullable(login)
		if login != "" && !v.Verified && historyBase != "" {
			if _, done := histories[login]; !done {
				histories[login] = verificationHistory(owner, name, login, historyBase)
			}
			author["prior_verification"] = histories[login]
		}
	}
}

func verificationHistory(owner, name, login, before string) any {
	var data []struct {
		Commit struct {
			Verification struct {
				Verified bool `json:"verified"`
			} `json:"verification"`
		} `json:"commit"`
	}
	path := fmt.Sprintf("repos/%s/%s/commits?sha=%s&author=%s&per_page=%d", owner, name, before, login, historySample)
	if msg := ghAPI(path, &data); msg != "" {
		return object{"error": msg}
	}
	verified := 0
	for _, c := range data {
		if c.Commit.Verification.Verified {
			verified++
		}
	}
	return object{"sampled": len(data), "verified": verified}
}

func datesOutOfOrder(clone repo, rng string) ([]object, error) {
	out, err := clone.git("log", "--format=%H %ct %P", rng)
	if err != nil {
		return nil, err
	}
	times := map[string]int64{}
	timeOf := func(sha string) (int64, bool) {
		if t, ok := times[sha]; ok {
			return t, true
		}
		t, err := strconv.ParseInt(strings.TrimSpace(clone.out("show", "-s", "--format=%ct", sha)), 10, 64)
		if err != nil {
			return 0, false
		}
		times[sha] = t
		return t, true
	}
	issues := []object{}
	for _, line := range strings.Split(strings.TrimSpace(out), "\n") {
		f := strings.Fields(line)
		if len(f) < 2 {
			continue
		}
		ct, err := strconv.ParseInt(f[1], 10, 64)
		if err != nil {
			continue
		}
		for _, parent := range f[2:] {
			if pct, ok := timeOf(parent); ok && ct < pct {
				issues = append(issues, object{"commit": f[0], "parent": parent, "committer_time": ct, "parent_committer_time": pct})
			}
		}
	}
	return issues, nil
}
