const path = require('node:path');
const vm = require('node:vm');

const [playwrightPath, reportDirectory, mode = '', probeJson = '[]', viewportJson] = process.argv.slice(2);
const renderOnly = mode.startsWith('render:');
const checkpoints = /^(staged|render):/.test(mode) ? mode.split(':')[1].split(',').map(Number) : [];
const structureProbes = JSON.parse(probeJson);
const { chromium } = require(playwrightPath);
const documentUrl = 'https://workspace-preview.invalid/document.html';
const viewportOptions = viewportJson ? JSON.parse(viewportJson) : { viewports: [{ width: 1440, height: 900 }] };
const policy = [
    "default-src 'none'",
    "script-src 'unsafe-inline'",
    "style-src 'unsafe-inline'",
    'img-src data: blob:',
    'media-src data: blob:',
    "form-action 'none'",
    "base-uri 'none'",
    'sandbox allow-scripts allow-same-origin',
].join('; ');

function clean(value) {
    return String(value).replace(/[\r\n\t]+/g, ' ').slice(0, 250);
}

function checkInlineSyntax(html) {
    for (const match of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)) {
        if (/\b(?:type|src)\s*=/i.test(match[1])) continue;
        const firstLine = html.slice(0, match.index + match[0].indexOf('>') + 1).split('\n').length;
        try {
            new vm.Script(match[2], { filename: 'staged.html', lineOffset: firstLine - 1 });
        } catch (error) {
            const [location = '', source = '', caret = ''] = String(error.stack).split('\n');
            const line = Number(location.split(':').at(-1));
            return { kind: 'syntax', line, column: caret.indexOf('^') + 1,
                source: source.slice(0, 250), message: clean(error.message) };
        }
    }
    return null;
}

async function openPage(browser, html, viewport, issues) {
    const context = await browser.newContext({
        viewport, offline: true, serviceWorkers: 'block', acceptDownloads: false,
    });
    const page = await context.newPage();
    let supplied = false;
    await context.route('**/*', async route => {
        if (!supplied && route.request().url() === documentUrl && route.request().isNavigationRequest()) {
            supplied = true;
            await route.fulfill({
                contentType: 'text/html; charset=utf-8',
                headers: { 'content-security-policy': policy },
                body: html,
            });
            return;
        }
        issues.add(`Запрос заблокирован: ${clean(route.request().url())}`);
        await route.abort();
    });
    await page.addInitScript(() => {
        window.addEventListener('securitypolicyviolation', event => {
            console.warn('INKLING_CSP ' + event.effectiveDirective + ' ' + event.blockedURI);
        });
    });
    page.on('console', message => {
        if (message.text().startsWith('INKLING_CSP ')) {
            issues.add(`Нарушение автономности: ${clean(message.text().slice(12))}`);
        }
    });
    page.on('pageerror', error => {
        const location = error.stack?.match(/workspace-preview\.invalid\/document\.html:(\d+:\d+)/)?.[1];
        issues.add(`JavaScript: ${clean(error.message)}${location ? ` (строка:столбец ${location})` : ''}`);
    });
    page.on('dialog', dialog => void dialog.dismiss().catch(() => {}));
    await page.goto(documentUrl, { waitUntil: 'domcontentloaded', timeout: 7000 });
    return page;
}

async function sample(page, label, viewport, issues, start) {
    await page.waitForTimeout(300);
    const firstPath = path.join(reportDirectory, `${label}-1.png`);
    const first = renderOnly ? null : await page.evaluate(() => document.querySelector('canvas')?.toDataURL());
    await page.screenshot({ path: firstPath, timeout: 5000 });
    if (renderOnly) {
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
        if (overflow > 1) issues.add(`Горизонтальное переполнение: ${overflow} px.`);
        return {
            stage: label,
            viewport: [viewport.width, viewport.height],
            elapsedMs: Math.round(performance.now() - start),
            failures: [...issues].slice(0, 6),
            screenshots: [firstPath],
        };
    }
    await page.waitForTimeout(300);
    const secondPath = path.join(reportDirectory, `${label}-2.png`);
    const second = await page.evaluate(() => document.querySelector('canvas')?.toDataURL());
    await page.screenshot({ path: secondPath, timeout: 5000 });
    const canvas = page.locator('canvas').first();
    const box = await canvas.count() ? await canvas.boundingBox({ timeout: 1500 }) : null;
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    const uniformCanvas = await page.evaluate(() => {
        const element = document.querySelector('canvas');
        const context = element?.getContext('2d');
        if (!context || !element.width || !element.height) return true;
        const pixels = context.getImageData(0, 0, element.width, element.height).data;
        for (let index = 4; index < pixels.length; index += 4) {
            if (pixels[index] !== pixels[0] || pixels[index+1] !== pixels[1] ||
                pixels[index+2] !== pixels[2] || pixels[index+3] !== pixels[3]) return false;
        }
        return true;
    });
    if (uniformCanvas) issues.add('Холст пустой или состоит из одного цвета.');
    const fullScreen = box && Math.abs(box.x) <= 2 && Math.abs(box.y) <= 2
        && Math.abs(box.width - viewport.width) <= 2 && Math.abs(box.height - viewport.height) <= 2;
    if (!fullScreen || overflow > 1) {
        issues.add(`Ожидался холст на весь экран. Размер и позиция холста: ${JSON.stringify(box)}. Горизонтальное переполнение: ${Math.max(0, overflow)} px.`);
    }
    if (first && first === second) {
        issues.add('Два кадра холста с интервалом от 300 мс совпали. Проверь, запускается ли анимация.');
    }
    return {
        stage: label,
        viewport: [viewport.width, viewport.height],
        elapsedMs: Math.round(performance.now() - start),
        failures: [...issues].slice(0, 6),
        screenshots: [firstPath, secondPath],
    };
}

async function sampleStaged(page, label, viewport, issues, start) {
    await page.waitForTimeout(100);
    const origin = performance.now();
    const timeline = {};
    const capturedAtMs = {};
    const measurements = {};
    for (const seconds of checkpoints) {
        const wait = seconds * 1000 - (performance.now() - origin);
        if (wait > 0) await page.waitForTimeout(wait);
        const capture = path.join(reportDirectory, `${label}-${seconds}s.png`);
        capturedAtMs[seconds] = Math.round(performance.now() - origin);
        if (capturedAtMs[seconds] > seconds * 1000 + 1000) {
            issues.add(`Пропущен контрольный момент ${seconds} с.`);
        }
        await page.screenshot({ path: capture, timeout: 5000 });
        timeline[seconds] = capture;
        if (structureProbes.length) {
            measurements[seconds] = await measureStructure(page);
            for (const measurement of measurements[seconds]) {
                if (!measurement.pass) issues.add(`Нет видимых деталей: ${measurement.label}, ${seconds} с.`);
            }
        }
    }
    const result = await sample(page, label, viewport, issues, start);
    return { ...result, timeline, capturedAtMs, measurements };
}

async function measureStructure(page) {
    return page.evaluate(probes => {
        const canvas = document.querySelector('canvas');
        const context = canvas?.getContext('2d');
        return probes.map(({ label, region: [left, top, right, bottom], min_edge_ratio }) => {
            if (!context) return { label, ratio: null, pass: false };
            const x = Math.floor(left * canvas.width);
            const y = Math.floor(top * canvas.height);
            const width = Math.ceil(right * canvas.width) - x;
            const height = Math.ceil(bottom * canvas.height) - y;
            if (width < 2 || height < 1) return { label, ratio: null, pass: false };
            const data = context.getImageData(x, y, width, height).data;
            let edges = 0;
            for (let row = 0; row < height; row++) {
                for (let column = 1; column < width; column++) {
                    const i = (row * width + column) * 4;
                    const contrast = Math.max(Math.abs(data[i] - data[i-4]),
                        Math.abs(data[i+1] - data[i-3]), Math.abs(data[i+2] - data[i-2]));
                    if (contrast >= 18) edges++;
                }
            }
            const ratio = edges / ((width - 1) * height);
            return { label, ratio, pass: ratio >= min_edge_ratio };
        });
    }, structureProbes);
}

async function main() {
    const input = [];
    for await (const chunk of process.stdin) input.push(chunk);
    const html = Buffer.concat(input).toString('utf8');
    const syntax = checkInlineSyntax(html);
    if (syntax) {
        process.stdout.write(JSON.stringify({ status: 'fail', checks: [
            { stage: 'syntax', failures: [`JavaScript: ${syntax.message} (строка ${syntax.line})`] }
        ], diagnostics: [syntax] }));
        return;
    }
    const browser = await chromium.launch({ channel: 'msedge', headless: true, timeout: 10000 });
    try {
        const { viewports, checkResize } = viewportOptions;
        const check = checkpoints.length ? sampleStaged : sample;
        const pages = await Promise.all(viewports.map(async viewport => {
            const label = `viewport-${viewport.width}x${viewport.height}`;
            const start = performance.now();
            const issues = new Set();
            const page = await openPage(browser, html, viewport, issues);
            return { page, result: await check(page, label, viewport, issues, start) };
        }));
        const checks = pages.map(({ result }) => result);
        if (checkResize) {
            const start = performance.now();
            const { page } = pages[0];
            await page.setViewportSize(viewports[1]);
            checks.push(await sample(page, 'viewport-resize', viewports[1], new Set(), start));
        }
        const status = checks.every(check => check.failures.length === 0) ? 'pass' : 'fail';
        process.stdout.write(JSON.stringify({ status, checks }));
    } finally {
        await browser.close();
    }
}

main().catch(error => {
    process.stderr.write(clean(error.message));
    process.exitCode = 1;
});
