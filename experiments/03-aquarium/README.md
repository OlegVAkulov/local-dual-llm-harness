# 03 · Aquarium

[Completed one-chat run and cache baseline](one-chat-results.md).

The experiment asked for a visually realistic animated aquarium in a single, offline Canvas 2D HTML file. The final saved revision passed Edge on desktop and mobile. The reviews did not establish the level of realism requested in the brief. The HTML is a technical checkpoint for the next comparison.

- [Original prompt](prompt.md)
- [Archived HTML](aquarium.html)
- [Desktop at 10 seconds](screenshots/desktop-10s.png) and [mobile at 10 seconds](screenshots/mobile-10s.png)
- [Artifact checksums](artifact-sha256.txt)

## What happened

1. After a technical pass, reviewers found simplified fish silhouettes. The first web queries returned rendering tutorials. Repairs to the glass and lighting left the silhouette problem open. A later overlay hid visible scene details, which Edge rejected. The earlier working revision remained available.
2. The review loop used a separate visual search for direct observations. Initial queries with viewpoint terms returned empty or irrelevant results. The models then proposed species names and agreed on a whole live zebrafish in profile. An independent relevance review kept the usable reference before repair. [Wikimedia Commons reference](https://commons.wikimedia.org/wiki/File:Zebrafisch.jpg).
3. The focused continuation started from a preserved Edge PASS. Across four repairs, changes were confined to `drawFish`. Each changed revision passed Edge at 1440 × 900 and 390 × 844 with captures at 0, 4, and 10 seconds. The two models reviewed the new evidence after every pass.
4. The last repair separated two tail endpoints and introduced a notch. The elongated body and fork are visible on the 10-second desktop frame. Fine tail detail is hard to distinguish on mobile. The paired model reviews did not reliably distinguish the baseline tail shape.

## What to carry forward

Use actual reference images when a review disputes visual fidelity. Separate search terms from what the reviewer must see in a result. Keep the last technical pass available, bind each repair to the checked hash, and recheck the affected visual detail after Edge.

The focused continuation reused approved inputs and exact saved candidates with the same local Inkling and Bonsai backends. Its test scope was supplied separately from the original prompt. This was a checkpoint continuation of the pilot, with five locally archived versions and 24 new frames. The published checkpoint has SHA-256 `831180cc93344f2996165126df080f864a3fc28b4f57529a88d78a2aedea3599`. See the [pilot implementation](../../docs/harness-pilot.md).
