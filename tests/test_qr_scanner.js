const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const scannerScript = fs.readFileSync(
    path.join(__dirname, '..', 'static', 'js', 'qr-scanner.js'),
    'utf8',
);

function makeScanner({
    BarcodeDetector,
    jsQR,
    isSecureContext = true,
    mediaDevices,
} = {}) {
    const listeners = {};
    let getUserMediaCalls = 0;
    const message = { textContent: '', className: '' };
    const video = {
        readyState: 2,
        srcObject: null,
        play: async () => {},
    };
    const cameraSelect = {
        value: '',
        addEventListener: (name, callback) => { listeners[`camera-${name}`] = callback; },
        add: () => {},
        replaceChildren: () => {},
    };
    const startButton = {
        addEventListener: (name, callback) => { listeners[`start-${name}`] = callback; },
    };
    const uploadInput = {
        files: [],
        value: '',
        addEventListener: (name, callback) => { listeners[`upload-${name}`] = callback; },
    };
    const root = {
        dataset: { mode: 'event', csrf: 'test-csrf-token' },
        querySelector(selector) {
            return {
                '[data-camera-video]': video,
                '[data-camera-select]': cameraSelect,
                '[data-camera-start]': startButton,
                '[data-qr-upload]': uploadInput,
                '[data-scan-message]': message,
            }[selector];
        },
    };
    const canvasContext = {
        drawImage: () => {},
        getImageData: () => ({ data: new Uint8ClampedArray(4) }),
    };
    const media = mediaDevices === undefined
        ? {
            async getUserMedia() {
                getUserMediaCalls += 1;
                return { getTracks: () => [{ stop: () => {} }] };
            },
            async enumerateDevices() { return []; },
        }
        : mediaDevices;
    const window = {
        BarcodeDetector,
        jsQR,
        isSecureContext,
        location: { origin: 'https://example.test', hostname: 'example.test' },
        addEventListener: () => {},
    };
    const context = {
        document: {
            querySelector: () => root,
            createElement: () => ({ getContext: () => canvasContext }),
        },
        window,
        navigator: media === null ? {} : { mediaDevices: media },
        location: window.location,
        HTMLMediaElement: { HAVE_CURRENT_DATA: 2 },
        requestAnimationFrame: () => {},
        Option: class {
            constructor(text, value) { this.text = text; this.value = value; }
        },
    };
    vm.runInNewContext(scannerScript, context);
    return {
        listeners,
        message,
        getUserMediaCalls: () => getUserMediaCalls,
    };
}

function detectorStub() {
    return class BarcodeDetector {
        async detect() { return []; }
    };
}

test('unsupported QR decoders show guidance without requesting camera access', async () => {
    const scanner = makeScanner({
        BarcodeDetector: undefined,
        jsQR: undefined,
    });

    assert.match(scanner.message.textContent, /QR decoding is unsupported or unavailable/i);
    await scanner.listeners['start-click']();
    assert.match(scanner.message.textContent, /cannot decode QR codes/i);
    assert.equal(scanner.getUserMediaCalls(), 0);
});

test('insecure origins explain HTTPS requirement and do not request the camera', async () => {
    const scanner = makeScanner({
        BarcodeDetector: detectorStub(),
        isSecureContext: false,
    });

    assert.match(scanner.message.textContent, /HTTPS is required/i);
    await scanner.listeners['start-click']();
    assert.match(scanner.message.textContent, /HTTPS is required/i);
    assert.equal(scanner.getUserMediaCalls(), 0);
});

test('camera permission denial is reported clearly', async () => {
    const scanner = makeScanner({
        BarcodeDetector: detectorStub(),
        mediaDevices: {
            async getUserMedia() {
                const error = new Error('denied');
                error.name = 'NotAllowedError';
                throw error;
            },
        },
    });

    await scanner.listeners['start-click']();
    assert.match(scanner.message.textContent, /permission was denied/i);
});

test('missing camera and a camera already in use have distinct messages', async t => {
    await t.test('no camera', async () => {
        const scanner = makeScanner({
            BarcodeDetector: detectorStub(),
            mediaDevices: {
                async getUserMedia() {
                    const error = new Error('no camera');
                    error.name = 'NotFoundError';
                    throw error;
                },
            },
        });
        await scanner.listeners['start-click']();
        assert.match(scanner.message.textContent, /No camera is available/i);
    });

    await t.test('camera in use', async () => {
        const scanner = makeScanner({
            BarcodeDetector: detectorStub(),
            mediaDevices: {
                async getUserMedia() {
                    const error = new Error('busy');
                    error.name = 'NotReadableError';
                    throw error;
                },
            },
        });
        await scanner.listeners['start-click']();
        assert.match(scanner.message.textContent, /already in use or unavailable/i);
    });
});

test('jsQR fallback starts camera scanning when BarcodeDetector is absent', async () => {
    const scanner = makeScanner({
        BarcodeDetector: undefined,
        jsQR: () => null,
    });

    await scanner.listeners['start-click']();
    assert.equal(scanner.getUserMediaCalls(), 1);
    assert.match(scanner.message.textContent, /Camera ready/i);
});

test('missing getUserMedia reports camera access as unavailable but retains image fallback', () => {
    const scanner = makeScanner({
        BarcodeDetector: undefined,
        jsQR: () => null,
        mediaDevices: null,
    });

    assert.match(scanner.message.textContent, /Camera access is unavailable/i);
});
