import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { apply } from '../scripts/html-edge-tool.mjs';

const relativeFile = path.join('pages', 'preview.html');

async function workspace(root, name, html) {
    const cwd = path.join(root, name);
    await mkdir(path.join(cwd, 'pages'), { recursive: true });
    await writeFile(path.join(cwd, relativeFile), html);
    return cwd;
}

async function assertReport(cwd, report, html) {
    assert.equal(report.status, 'pass', JSON.stringify(report.checks));
    assert.equal(report.file_path, relativeFile);
    assert.equal(report.sha256, createHash('sha256').update(html).digest('hex'));
    const directory = path.dirname(report.report_path);
    assert.equal(path.dirname(directory), path.join(cwd, 'harness-drafts'));
    assert.match(path.basename(directory), /^edge-/);
    assert.deepEqual(JSON.parse(await readFile(report.report_path, 'utf8')), report);
    for (const check of report.checks) {
        assert.ok(check.screenshots.length);
        for (const imagePath of check.screenshots) {
            assert.equal(path.dirname(imagePath), directory);
            assert.equal((await readFile(imagePath)).subarray(0, 8).toString('hex'), '89504e470d0a1a0a');
        }
    }
}

test('HTML verification follows the active workspace and requested viewports', async t => {
    const root = await mkdtemp(path.join(tmpdir(), 'harness-edge-test-'));
    t.after(() => rm(root, { recursive: true, force: true }));
    const firstHtml = '<!doctype html><title>Project A</title><main>First page</main>';
    const secondHtml = '<!doctype html><title>Project B</title><main>Second page</main>';
    const first = await workspace(root, 'first project', firstHtml);
    const second = await workspace(root, 'second project', secondHtml);
    const tools = [];
    let active = first;
    apply({
        tools: { register: tool => tools.push(tool) },
        workingDirectory: { ensure: async () => active },
    });
    assert.deepEqual(tools.map(tool => tool.name), ['check_html']);
    const [checker] = tools;
    const execution = { agent: {}, signal: AbortSignal.timeout(30000) };

    const rejected = await checker.execute({ file_path: path.join(second, relativeFile) }, execution);
    assert.equal(rejected.status, 'check_error');
    await assert.rejects(access(path.join(first, 'harness-drafts')), { code: 'ENOENT' });
    await assert.rejects(access(path.join(second, 'harness-drafts')), { code: 'ENOENT' });

    const standard = await checker.execute({ file_path: relativeFile }, execution);
    await assertReport(first, standard, firstHtml);
    assert.deepEqual(standard.checks.map(check => check.viewport), [[1440, 900]]);

    active = second;
    const explicit = await checker.execute({
        file_path: path.join(second, relativeFile),
        viewports: [{ width: 800, height: 600 }, { width: 640, height: 480 }],
        check_resize: true,
    }, execution);
    await assertReport(second, explicit, secondHtml);
    assert.deepEqual(explicit.checks.map(check => [check.stage, check.viewport]), [
        ['viewport-800x600', [800, 600]],
        ['viewport-640x480', [640, 480]],
        ['viewport-resize', [640, 480]],
    ]);
});

test('Canvas 2D stays offline and Three.js permits only the declared modules', async t => {
    const root = await mkdtemp(path.join(tmpdir(), 'harness-edge-test-'));
    t.after(() => rm(root, { recursive: true, force: true }));
    const animated = `<!doctype html><style>body{margin:0}canvas{display:block;width:100vw;height:100vh}</style>
        <canvas width="64" height="64"></canvas><script>
        const ctx = document.querySelector('canvas').getContext('2d');
        let frame = 0;
        setInterval(() => { ctx.fillStyle = 'black'; ctx.fillRect(0,0,64,64);
            ctx.fillStyle = 'white'; ctx.fillRect(frame++ % 48, 0, 15, 15); }, 40);
        </script>`;
    const project = await workspace(root, 'offline project', animated);
    let checker;
    apply({ tools: { register: tool => { checker = tool; } }, workingDirectory: { ensure: async () => project } });
    const run = args => checker.execute({ file_path: relativeFile, ...args },
        { agent: {}, signal: AbortSignal.timeout(60000) });
    const offline = await run({ kind: 'canvas_animation', timeline_seconds: [0] });
    await assertReport(project, offline, animated);
    assert.equal(offline.checks[0].assertions['canvas-motion'], 'pass');
    assert.equal(offline.checks[0].modules, undefined);

    const core = 'https://unpkg.com/three@0.160.0/build/three.module.js';
    await writeFile(path.join(project, relativeFile), `<script type="module" src="${core}"></script>`);
    const blockedOffline = await run({});
    assert.equal(blockedOffline.status, 'fail');
    assert.match(blockedOffline.checks[0].failures.join('\n'), /three\.module\.js/);

    const otherAddon = 'https://unpkg.com/three@0.160.0/examples/jsm/controls/FlyControls.js';
    await writeFile(path.join(project, relativeFile), `<script type="module" src="${otherAddon}"></script>`);
    const blockedThree = await run({ kind: 'threejs_animation' });
    assert.equal(blockedThree.status, 'fail');
    assert.deepEqual(blockedThree.checks[0].modules, []);
    assert.match(blockedThree.checks[0].failures.join('\n'), /FlyControls\.js/);
});

test('Offline page checks see composited WebGL frames and caught rendering failures', async t => {
    const root = await mkdtemp(path.join(tmpdir(), 'harness-webgl-test-'));
    t.after(() => rm(root, { recursive: true, force: true }));
    const animated = `<!doctype html><canvas width="96" height="96"></canvas><script>
        const gl = document.querySelector('canvas').getContext('webgl2');
        function draw() {
            gl.clearColor((performance.now() % 1600) / 1600, 0, 0, 1);
            gl.clear(gl.COLOR_BUFFER_BIT);
            requestAnimationFrame(draw);
        }
        requestAnimationFrame(draw);
        </script>`;
    const project = await workspace(root, 'offline webgl project', animated);
    let checker;
    apply({ tools: { register: tool => { checker = tool; } }, workingDirectory: { ensure: async () => project } });
    const run = () => checker.execute({ file_path: relativeFile, kind: 'page' },
        { agent: {}, signal: AbortSignal.timeout(60000) });
    const rendered = await run();
    await assertReport(project, rendered, animated);
    assert.equal(rendered.checks[0].assertions['canvas-motion'], 'pass');

    await writeFile(path.join(project, relativeFile),
        '<!doctype html><script>console.error("The frame failed")</script>');
    const failed = await run();
    assert.equal(failed.status, 'fail');
    assert.match(failed.checks[0].failures.join('\n'), /The frame failed/);
});
