# Experiment methodology

1. Freeze the prompt, optional reference set, context, available tools, and the acceptance rubric. Run each candidate in a new chat with a clean output directory.
2. Save each result and its hash outside the benchmark workspace. Record model and runtime revisions, first write, time to verification, final wall time, and the model requests for parallel phases.
3. Use actual tool evidence for technical checks. For the Canvas task, exercise desktop and mobile sizes, resizing, runtime errors, external requests, animation, and late-state regressions. Inspect the output’s visual quality separately.
4. Report aborts, rejected outputs, retries, user assists, and diagnostic scaffolding. Keep assisted and clean runs distinct. Disclose changes in context, input images, or inference settings across baselines.
5. Repeat the same protocol on several different tasks before making broad claims. A comparison with a larger-parameter model needs that model in the control set.
