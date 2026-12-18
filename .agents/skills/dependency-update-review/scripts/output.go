package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
)

func writeJSON(file string, v any) error {
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	enc.SetIndent("", "  ")
	if err := enc.Encode(v); err != nil {
		return err
	}
	return os.WriteFile(file, buf.Bytes(), 0o644)
}

// runSummarize prints summary.json with each commit reduced to the fields a
// reviewer scans first, so that long ranges fit in a reviewer's context.
func runSummarize(args []string) error {
	if len(args) != 1 {
		return errors.New("usage: summarize OUT_DIR")
	}
	data, err := os.ReadFile(filepath.Join(args[0], "summary.json"))
	if err != nil {
		return err
	}
	var info object
	if err := json.Unmarshal(data, &info); err != nil {
		return err
	}
	if commits, ok := info["commits"].([]any); ok {
		digest := make([]object, 0, len(commits))
		for _, c := range commits {
			c, _ := c.(object)
			author, _ := c["author"].(object)
			committer, _ := c["committer"].(object)
			verification, _ := c["verification"].(object)
			login := author["login"]
			if login == nil {
				login = author["name"]
			}
			digest = append(digest, object{
				"sha":           c["sha"],
				"subject":       c["subject"],
				"author":        login,
				"new_author":    author["seen_before_old_rev"] == false,
				"new_committer": committer["seen_before_old_rev"] == false,
				"verified":      verification["verified"],
			})
		}
		info["commits"] = digest
	}
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	enc.SetIndent("", "  ")
	if err := enc.Encode(info); err != nil {
		return err
	}
	_, err = os.Stdout.Write(buf.Bytes())
	return err
}
