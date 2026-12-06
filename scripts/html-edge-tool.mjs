import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { lstat, mkdir, mkdtemp, open, realpath, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const name = 'html-edge-tool';
export const inject = ['tools', 'workingDirectory'];

const maxHtmlBytes = 512 * 1024;
const checker = fileURLToPath(new URL('./canvas-edge-check.cjs', import.meta.url));
const require = createRequire(import.meta.url);

function playwright() {
    try {
        return require.resolve('playwright');
    } catch (error) {
        if (error.code !== 'MODULE_NOT_FOUND') throw error;
        return require.resolve(path.join(homedir(), '.cache/codex-runtimes/codex-primary-runtime',
            'dependencies/node/node_modules/playwright'));
    }
}

async function readHtml(cwd, filePath, signal) {
    if (typeof filePath !== 'string' || !/\.html?$/i.test(filePath) || filePath.split(/[\\/]/).includes('..')) {
        throw new Error('Use a path to an HTML file inside the current workspace.');
    }
    const root = path.parse(filePath).root;
    if ((root && !path.isAbsolute(filePath)) || filePath.slice(root.length).includes(':')) {
        throw new Error('Use a path to a regular HTML file inside the current workspace.');
    }
    const workspace = await realpath(cwd);
    const requested = path.resolve(workspace, filePath);
    const relative = path.relative(workspace, requested);
    if (path.isAbsolute(relative) || relative.split(path.sep)[0] === '..') {
        throw new Error('The HTML file must be inside the current workspace.');
    }
    const resolved = await realpath(requested);
    if (path.relative(resolved, requested) || !(await lstat(requested)).isFile()) {
        throw new Error('Use a regular HTML file inside the current workspace.');
    }
    const file = await open(resolved, 'r');
    try {
        if (!(await file.stat()).isFile()) throw new Error('The HTML path no longer names a regular file.');
        const bytes = Buffer.alloc(maxHtmlBytes + 1);
        let length = 0;
        while (length < bytes.length) {
            signal.throwIfAborted();
            const { bytesRead } = await file.read(bytes, length, bytes.length - length, length);
            if (!bytesRead) break;
            length += bytesRead;
        }
        if (!length || length > maxHtmlBytes) throw new Error('The HTML file must contain 1 to 524288 bytes.');
        return { bytes: bytes.subarray(0, length), relative, workspace };
    } finally {
        await file.close();
    }
}

async function createReportDirectory(workspace) {
    const reports = path.join(workspace, 'harness-drafts');
    try {
        await mkdir(reports);
    } catch (error) {
        if (error.code !== 'EEXIST') throw error;
    }
    if (!(await lstat(reports)).isDirectory() || path.relative(reports, await realpath(reports))) {
        throw new Error('harness-drafts must be a regular directory inside the current workspace.');
    }
    return mkdtemp(path.join(reports, 'edge-'));
}

function runEdge(html, reportDirectory, mode, viewportOptions, signal) {
    return new Promise((resolve, reject) => {
        const browserCheck = spawn(process.execPath, [
            checker, playwright(), reportDirectory, mode, '[]', JSON.stringify(viewportOptions),
        ], {
            env: { ...process.env, ELECTRON_RUN_AS_NODE: '1' },
            windowsHide: true,
            signal,
            timeout: 54000,
            stdio: ['pipe', 'pipe', 'pipe'],
        });
        let output = '';
        let diagnostics = '';
        browserCheck.stdout.setEncoding('utf8').on('data', chunk => { output += chunk; });
        browserCheck.stderr.setEncoding('utf8').on('data', chunk => { diagnostics = (diagnostics + chunk).slice(-400); });
        browserCheck.on('error', reject);
        browserCheck.stdin.on('error', error => {
            if (error.code !== 'EPIPE') reject(error);
        });
        browserCheck.on('close', code => {
            if (code !== 0) {
                reject(new Error(diagnostics || 'Edge verification did not complete.'));
                return;
            }
            try {
                resolve(JSON.parse(output));
            } catch (error) {
                reject(error);
            }
        });
        browserCheck.stdin.end(html);
    });
}

export function apply(ctx) {
    ctx.tools.register({
        name: 'check_html',
        description: 'Check an existing HTML file and save Edge frames in the active workspace. Use page for offline rendering, canvas_animation for full-screen animated Canvas 2D, or threejs_animation when the task permits the supported Three.js CDN imports. Inspect the rendered frames for visual requirements. Add sizes or a resize test only when the task requires them.',
        parameters: {
            type: 'object', additionalProperties: false, required: ['file_path'],
            properties: {
                file_path: { type: 'string', description: 'Relative or absolute HTML path inside the current workspace.' },
                kind: { type: 'string', enum: ['page', 'canvas_animation', 'threejs_animation'],
                    description: 'Default: page. threejs_animation checks a full-screen animated WebGL canvas and permits only Three.js 0.160.0 core, OrbitControls and RoomEnvironment from unpkg.com.' },
                timeline_seconds: { type: 'array', items: { type: 'integer' },
                    description: 'One to three increasing checkpoints from 0 to 30 seconds, starting at 0. Defaults to [0] for a page and [0, 4, 10] for Canvas animation.' },
                viewports: { type: 'array', minItems: 1, maxItems: 4,
                    items: { type: 'object', required: ['width', 'height'], additionalProperties: false,
                        properties: { width: { type: 'integer', minimum: 1, maximum: 8192 },
                            height: { type: 'integer', minimum: 1, maximum: 8192 } } },
                    description: 'Only the screen sizes required by the task. Default: a single 1440 by 900 capture.' },
                check_resize: { type: 'boolean',
                    description: 'Also check resizing from the first to the second size when required by the task.' },
            },
        },
        output: {
            schema: { type: 'object', additionalProperties: true },
            render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
        },
        timeoutMs: 60000,
        async execute(args, exec) {
            if (!exec.agent) throw new Error('HTML verification requires an active Harness session.');
            const kind = args.kind ?? 'page';
            const timeline = args.timeline_seconds ?? (kind === 'canvas_animation' ? [0, 4, 10] : [0]);
            const viewports = args.viewports ?? [{ width: 1440, height: 900 }];
            const checkResize = args.check_resize ?? false;
            try {
                if (timeline.length < 1 || timeline.length > 3 || timeline[0] !== 0 || timeline.some((second, index) =>
                    !Number.isInteger(second) || second > 30 || (index && second <= timeline[index - 1]))) {
                    throw new Error('Choose one to three increasing times starting at zero, up to 30 seconds.');
                }
                const sizes = new Set(viewports.map(({ width, height }) => `${width}x${height}`));
                if (sizes.size !== viewports.length || (checkResize && viewports.length < 2)) {
                    throw new Error('Choose distinct screen sizes. A resize check requires two sizes.');
                }
                const cwd = await ctx.workingDirectory.ensure(exec.agent, exec.signal);
                const { bytes, relative, workspace } = await readHtml(cwd, args.file_path, exec.signal);
                const sha256 = createHash('sha256').update(bytes).digest('hex');
                const html = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
                const directory = await createReportDirectory(workspace);
                const mode = { page: 'render', canvas_animation: 'staged', threejs_animation: 'threejs' }[kind];
                const result = await runEdge(html, directory, `${mode}:${timeline.join(',')}`,
                    { viewports, checkResize }, exec.signal);
                const report = { ...result, file_path: relative, sha256, report_path: path.join(directory, 'report.json') };
                await writeFile(report.report_path, JSON.stringify(report, null, 2) + '\n', { flag: 'wx' });
                return report;
            } catch (error) {
                exec.signal.throwIfAborted();
                return { status: 'check_error', checks: [{ stage: 'edge', failures: [error.message] }] };
            }
        },
    });
}
