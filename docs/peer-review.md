# One-chat peer review

Set `PAIR_WORKFLOW=peer-review` before starting the gateway to use the workflow restored after the first Canvas experiments. Inkling leads with effort 0.7. Bonsai reviews at medium effort. Both use the agent client's configured tool interface. The default gateway retains its earlier `universal` mode for existing clients.

The author works in the folder open in the client and saves each usable deliverable there with the client's file tools. Bonsai reviews the first successful task list, each confirmed write or edit, and actual verification results. If a checker produces frames, the gateway can send the opened images for review. An output listed by path in `generated_files` is reviewed when the author reads it. The reviewer returns concrete findings to the author in the same turn. A technical pass can therefore lead to a targeted edit and another check.

Open `/reviews` on the gateway's loopback address to see the completed review notes. The page reads recent findings from memory. It makes no model calls and adds no content to chat history.

Bonsai's notes are appended to the end of Inkling's request. With the same tools and history, changing the notes preserves the rendered prompt prefix. Measure actual cache reuse in a fresh session because the client can also change earlier context or tool declarations.

After two failed calls to the same tool without a successful write or check, Bonsai is asked to review both failures. The author can also explicitly request a review of a blocker. Register the optional stdio MCP server as `pair_help` with Python's `mcp` package installed.

~~~bash
python -B orchestrator/gateway.py --help-mcp 8081 ./runs/help
~~~

The second argument is the port of the reviewer backend as seen by the MCP process. The final argument is the local directory for consultation metrics. Use the optional gated pilot for experiments that require a formally approved plan or versioned acceptance. [Gated pilot](harness-pilot.md)

## Why we restored this workflow

In the strongest Canvas run, Inkling authored the file through Harness and used Bonsai's feedback on actual rendered frames to make targeted edits. An Edge pass established that the artifact ran. Wheel placement and late-frame vegetation still needed a separate visual judgment. [Canvas run evidence](../experiments/01-canvas-car/results.md)

The subsequent parallel Canvas run got an earlier Edge pass but produced visible defects. In finance, strict plan checks could stop work before the first file. The first real one-chat finance run produced files with the native tools, but its review trigger was too narrow and Bonsai never entered the turn. The staged tests now cover early reviewer participation and help with a repeated tool failure. A new end-to-end run is needed to measure the effect on final quality and elapsed time. [Finance run evidence](../experiments/02-financial-reconciliation/results.md)

## Windows workspace access

Harness uses a restricted Windows token in workspace-write mode. On folders whose owner lacks the explicit right to apply a low-integrity label, native PowerShell can fail at workspace preparation with Win32 5. The optional Cordis plugin at `scripts/harness-workspace-acl.js` handles this particular failure using the workspace path in the native sandbox policy. It adds a non-inheriting `WRITE_OWNER` entry for the current owner on that folder and retries the same provider once. The original confinement remains in effect. Other errors, foreign-owned folders, and reparse-point directories retain their usual behavior.

To enable the plugin in Harness, add an insert patch to the desktop profile and set `name` to the file URI of the local copy of the plugin.

~~~yaml
- insert:
    - id: harness-workspace-acl
      name: file:///C:/tools/harness-workspace-acl.js
~~~

This plugin was verified with the installed Harness CLI on an unprepared folder. The same native command received Win32 5 in the baseline and successfully wrote and read a local probe with the plugin enabled. No model changes were needed.

## HTML verification in the active project

Install Playwright for Node and Microsoft Edge. Keep `scripts/html-edge-tool.mjs` and `scripts/canvas-edge-check.cjs` in the same directory. Add the native plugin as an insert in the desktop profile, using the local module's file URI as shown above. The tool accepts relative and absolute HTML paths inside the working directory reported by Harness at the time of the call.

Page mode checks rendering at one viewport by default. Set `viewports` when the task needs specific screen sizes and `check_resize` when it needs resize testing. Canvas animation mode also captures a timeline and checks motion. The report and frames are saved in a new run directory under `harness-drafts/` in the active project. The report includes the SHA-256 of the checked file and paths to the frames. The installed Harness was tested with identically named files in different working directories and attempts to read outside the active directory.

For a full-screen Three.js animation whose brief permits CDN imports, set `kind` to `threejs_animation`. The preview stays offline. The checker supplies the Three.js 0.160.0 core, `OrbitControls.js` and `RoomEnvironment.js` from their exact unpkg URLs. It records the modules separately from WebGL draw and frame-motion assertions. Default `page` and `canvas_animation` both reject network dependencies.

Keep project-specific verifiers out of the shared client registry. Register them only in the separate benchmark profile that requires them. Start a fresh client session after changing the tools so the test starts with one registry. Changes to the HTML checker or its regression test run a real Edge check before publication. Run it locally with `node --test tests/test_html_edge_tool.mjs`.

## Financial benchmark verifier

The optional verifier reads the synthetic benchmark from its configured workspace. Install Python's `mcp` package and have OpenSSH resolve an approved Linux verification host with a known key and a working `bwrap` installation.

~~~bash
python -B orchestrator/finance_check.py --brief ./prompt.md --ssh-target user@host.example
~~~

Register this as a stdio MCP server. Call `verify_workspace_reconciliation` with the absolute path of the opened folder that holds the configured prompt and six saved input files. The verifier reads them, computes a package hash, runs the candidate in a restricted environment, and returns the report and output contents. It is an adapter for the published finance benchmark. [Measured run and checks](../experiments/02-financial-reconciliation/results.md)
