// Command scripts collects upstream context for dependency update reviews.
//
// Run it with the scripts directory as the module root:
//
//	go -C <skill-dir>/scripts run . collect [--ref REF] [--out DIR] OWNER/REPO OLD NEW
//	go -C <skill-dir>/scripts run . summarize OUT_DIR
package main

import (
	"fmt"
	"os"
)

const usage = `usage:
  collect [--ref REF] [--out DIR] OWNER/REPO OLD NEW
      Compare OWNER/REPO between the OLD and NEW commits (prefer full SHAs;
      pass "-" as OLD when there is none) and write summary.json, diff.patch,
      generated.patch, release-notes.md, and log.txt to DIR, a new temporary directory by default. Prints the
      absolute path of the directory. Requires git and an authenticated gh
      CLI. Upstream code is only read, never executed.
  summarize OUT_DIR
      Print OUT_DIR/summary.json with each commit reduced to one line.
`

func main() {
	if len(os.Args) < 2 {
		fmt.Fprint(os.Stderr, usage)
		os.Exit(2)
	}
	var err error
	switch os.Args[1] {
	case "collect":
		err = runCollect(os.Args[2:])
	case "summarize":
		err = runSummarize(os.Args[2:])
	case "-h", "--help", "help":
		fmt.Print(usage)
		return
	default:
		fmt.Fprintf(os.Stderr, "unknown subcommand %q\n%s", os.Args[1], usage)
		os.Exit(2)
	}
	if err != nil {
		fmt.Fprintf(os.Stderr, "%s: %v\n", os.Args[1], err)
		os.Exit(1)
	}
}
