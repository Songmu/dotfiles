package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os/exec"
	"strings"
)

func run(name string, args ...string) (string, error) {
	cmd := exec.Command(name, args...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout, cmd.Stderr = &stdout, &stderr
	if err := cmd.Run(); err != nil {
		return stdout.String(), fmt.Errorf("%s %s failed: %s", name, strings.Join(args, " "), strings.TrimSpace(stderr.String()))
	}
	return stdout.String(), nil
}

type repo string

// git runs git against the bare clone and returns its output, or an error.
// Fixed settings keep paths unquoted and diff prefixes predictable regardless
// of the user's Git configuration.
func (r repo) git(args ...string) (string, error) {
	base := []string{"--git-dir=" + string(r), "-c", "core.quotePath=false", "-c", "diff.noprefix=false",
		"-c", "diff.mnemonicPrefix=false", "-c", "diff.relative=false", "-c", "color.ui=never"}
	return run("git", append(base, args...)...)
}

// out runs git and returns its output, ignoring failures like Python's check=False.
func (r repo) out(args ...string) string {
	s, _ := r.git(args...)
	return s
}

func (r repo) ok(args ...string) bool {
	_, err := r.git(args...)
	return err == nil
}

// ghAPI calls the GitHub REST API through gh. It returns the decoded JSON or an
// error message that callers record instead of failing.
func ghAPI(path string, v any) string {
	out, err := run("gh", "api", "-H", "X-GitHub-Api-Version: 2026-03-10", path)
	if err != nil {
		return err.Error()
	}
	if err := json.Unmarshal([]byte(out), v); err != nil {
		return fmt.Sprintf("cannot decode %s: %v", path, err)
	}
	return ""
}
