import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { lstat, mkdir, mkdtemp, open, realpath } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { homedir, tmpdir } from 'node:os';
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
        return { bytes: bytes.subarray(0, length), relative };
    } finally {
        await file.close();
    }
}

function runEdge(html, reportDirectory, mode, signal) {
    return new Promise((resolve, reject) => {
        const browserCheck = spawn(process.execPath, [checker, playwright(), reportDirectory, mode], {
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
        description: 'Open an existing self-contained HTML file in local Edge. Check JavaScript, page rendering, and desktop/mobile frames. Use canvas_animation only when the task requires a full-screen animated Canvas 2D. Inspect the returned screenshots for visual requirements.',
        parameters: {
            type: 'object', additionalProperties: false, required: ['file_path'],
            properties: {
                file_path: { type: 'string', description: 'Relative or absolute HTML path inside the current workspace.' },
                kind: { type: 'string', enum: ['page', 'canvas_animation'], description: 'Default: page.' },
                timeline_seconds: { type: 'array', items: { type: 'integer' },
                    description: 'One to three increasing checkpoints from 0 to 30 seconds, starting at 0. Defaults to [0] for a page and [0, 4, 10] for Canvas animation.' },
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
            try {
                if (timeline.length < 1 || timeline.length > 3 || timeline[0] !== 0 || timeline.some((second, index) =>
                    !Number.isInteger(second) || second > 30 || (index && second <= timeline[index - 1]))) {
                    throw new Error('Choose one to three increasing times starting at zero, up to 30 seconds.');
                }
                const cwd = await ctx.workingDirectory.ensure(exec.agent, exec.signal);
                const { bytes, relative } = await readHtml(cwd, args.file_path, exec.signal);
                const sha256 = createHash('sha256').update(bytes).digest('hex');
                const html = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
                const reports = path.join(process.env.LOCALAPPDATA || tmpdir(), 'Harness HTML QA');
                await mkdir(reports, { recursive: true });
                const directory = await mkdtemp(path.join(reports, 'edge-'));
                const mode = kind === 'canvas_animation' ? 'staged' : 'render';
                const result = await runEdge(html, directory, `${mode}:${timeline.join(',')}`, exec.signal);
                return { ...result, file_path: relative, sha256 };
            } catch (error) {
                exec.signal.throwIfAborted();
                return { status: 'check_error', checks: [{ stage: 'edge', failures: [error.message] }] };
            }
        },
    });
}
