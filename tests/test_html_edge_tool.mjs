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
