# 2-minute pitch and demo script (Track 6)

**Before you start (not counted):** stack up, signed in, resume uploaded and confirmed, a short job posting on the clipboard, extension loaded, `test-form.html` open in a second tab. Rehearse: the model takes tens of seconds per step, so press Check early and talk while it runs.

| Time | Do | Say |
| --- | --- | --- |
| 0:00-0:20 | Show the home page. | "Students applying to dozens of jobs lose hours retyping details, rewriting resumes and guessing their fit. Generic AI tools invent experience and send personal data to the cloud. This is our Track 6 project, AI for Everyday Life: a local assistant that never leaves this laptop." |
| 0:20-0:35 | Open Profile; point at the contact fields and Confirm. | "It reads my real resume, pulls my links and contact details automatically, and I confirm it. Nothing is used until I approve it." |
| 0:35-1:05 | Check a job: paste the posting, press Check. While it runs show the architecture diagram in the README, then the fit report. | "A local Qwen model extracts the requirements. Embeddings and pgvector find the closest line in my profile for each one. Every score shows its evidence line and similarity. The score itself is a plain rule, not AI, and we label it that way." |
| 1:05-1:25 | Tailor resume; show the ATS breakdown; approve. | "It drafts a tailored resume, but a check rejects any number or tool that is not in my profile, so it cannot invent experience. The ATS score shows its three parts." |
| 1:25-1:45 | Switch to `test-form.html`; Read form, then Fill. | "The extension fills the form from my confirmed profile. It skips passwords and file fields, and it never submits. I do." |
| 1:45-2:00 | Show `eval/matching/results.md`. | "We measured it. It finds the right evidence line 97% of the time against 77% for keyword matching. Limits: our similarity thresholds are too strict, so the LLM re-rank carries that gap and we have not measured it yet. The test set is small and author-labelled, and speed is about 14 tokens per second on this GPU." |

If something fails live, say what happened and move on; do not switch to a recording.

Not yet verified: the web UI and extension have not been run in a real browser, and the timing is an estimate. Rehearse this exact path with a stopwatch.
