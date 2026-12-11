(() => {
    const root = document.querySelector('[data-qr-scanner]');
    if (!root) return;

    const video = root.querySelector('[data-camera-video]');
    const cameraSelect = root.querySelector('[data-camera-select]');
    const startButton = root.querySelector('[data-camera-start]');
    const uploadInput = root.querySelector('[data-qr-upload]');
    const message = root.querySelector('[data-scan-message]');
    const canvas = document.createElement('canvas');
    const context = canvas.getContext('2d', { willReadFrequently: true });
    const mediaDevices = navigator.mediaDevices;
    let detector = null;
    let stream = null;
    let scanning = false;
    let processing = false;
    let lastFrameAt = 0;
    const eventActions = new Map();

    if (typeof window.BarcodeDetector === 'function') {
        try {
            detector = new window.BarcodeDetector({ formats: ['qr_code'] });
        } catch {
            detector = null;
        }
    }

    const hasQrDecoder = () => (
        detector !== null || typeof window.jsQR === 'function'
    );

    const showMessage = (text, kind) => {
        message.textContent = text;
        message.className = `my-3 alert alert-${kind || 'info'}`;
    };

    const stopCamera = () => {
        scanning = false;
        if (stream) {
            stream.getTracks().forEach(track => track.stop());
            stream = null;
        }
        video.srcObject = null;
    };

    const decodeQr = async source => {
        if (detector) {
            try {
                const codes = await detector.detect(source);
                if (codes.length) return codes[0].rawValue;
                if (typeof window.jsQR !== 'function') return null;
            } catch {
                if (typeof window.jsQR !== 'function') throw new Error(
                    'QR detection failed. Try another camera or upload a clearer QR image.'
                );
            }
        }

        if (typeof window.jsQR !== 'function') {
            throw new Error(
                'QR decoding is unavailable in this browser. Use a current Chrome or Edge browser.'
            );
        }

        const width = source.videoWidth || source.naturalWidth || source.width;
        const height = source.videoHeight || source.naturalHeight || source.height;
        if (!width || !height || !context) return null;

        const scale = Math.min(1, 1280 / Math.max(width, height));
        const outputWidth = Math.max(1, Math.round(width * scale));
        const outputHeight = Math.max(1, Math.round(height * scale));
        canvas.width = outputWidth;
        canvas.height = outputHeight;
        context.drawImage(source, 0, 0, outputWidth, outputHeight);
        const pixels = context.getImageData(0, 0, outputWidth, outputHeight);
        const code = window.jsQR(
            pixels.data,
            outputWidth,
            outputHeight,
            { inversionAttempts: 'attemptBoth' },
        );
        return code ? code.data : null;
    };

    const getCurrentCoordinates = () => new Promise((resolve, reject) => {
        if (!navigator.geolocation || typeof navigator.geolocation.getCurrentPosition !== 'function') {
            reject(new Error('GPS location unavailable in this browser.'));
            return;
        }
        showMessage('Location permission required to verify attendance. Getting current location…', 'info');
        navigator.geolocation.getCurrentPosition(
            position => resolve({
                latitude: position.coords.latitude,
                longitude: position.coords.longitude,
            }),
            error => {
                if (error.code === 1) {
                    reject(new Error('Location permission required. Allow location access and scan again.'));
                } else {
                    reject(new Error('GPS location unavailable. Check your device location and retry.'));
                }
            },
            { enableHighAccuracy: true, maximumAge: 0, timeout: 15000 },
        );
    });

    const submitEventCode = async rawValue => {
        let target;
        try {
            target = new URL(rawValue);
        } catch {
            throw new Error('This is not a valid event attendance QR code.');
        }
        if (target.origin !== window.location.origin || target.search || target.hash) {
            throw new Error('Scan the event QR code for this website.');
        }
        if (!/^\/events\/\d+\/check-in\/[A-Za-z0-9._-]+$/.test(target.pathname)) {
            throw new Error('This QR code is not an event attendance code.');
        }
        const coordinates = await getCurrentCoordinates();
        const payload = { ...coordinates };
        if (eventActions.has(target.pathname)) {
            payload.action = eventActions.get(target.pathname);
        }
        let response;
        let result;
        try {
            response = await fetch(target.pathname, {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': root.dataset.csrf,
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: JSON.stringify(payload),
            });
            result = await response.json();
        } catch {
            throw new Error('Location verification failed. Please retry.');
        }
        const distance = Number.isFinite(result.distance_meters)
            ? ` Distance: ${result.distance_meters} m.`
            : '';
        if (!response.ok || !result.ok) {
            throw new Error(`${result.message || 'Location verification failed.'}${distance}`);
        }
        eventActions.set(target.pathname, result.next_action || 'check_in');
        return `${result.message}${distance}`;
    };

    const submitVolunteerCode = async rawValue => {
        const match = /^CVMSV1:([A-Za-z0-9_-]+)$/.exec(rawValue);
        if (!match) {
            throw new Error('This is not a valid volunteer QR code.');
        }
        const response = await fetch(root.dataset.postUrl, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': root.dataset.csrf
            },
            body: JSON.stringify({ token: match[1] })
        });
        const result = await response.json();
        if (!response.ok || !result.ok) {
            throw new Error(result.message || 'Volunteer attendance could not be recorded.');
        }
        return `${result.message} ${result.volunteer_name}`;
    };

    const handleCode = async rawValue => {
        if (processing) return;
        processing = true;
        stopCamera();
        showMessage('QR code detected. Verifying attendance…', 'info');
        try {
            const result = root.dataset.mode === 'volunteer'
                ? await submitVolunteerCode(rawValue)
                : await submitEventCode(rawValue);
            showMessage(result, 'success');
            processing = false;
        } catch (error) {
            showMessage(error.message || 'The QR code could not be verified.', 'danger');
            processing = false;
        }
    };

    const scanFrames = async () => {
        if (!scanning) return;
        if (processing || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
            requestAnimationFrame(scanFrames);
            return;
        }
        if (Date.now() - lastFrameAt < 120) {
            requestAnimationFrame(scanFrames);
            return;
        }
        lastFrameAt = Date.now();
        try {
            const rawValue = await decodeQr(video);
            if (rawValue) {
                await handleCode(rawValue);
                return;
            }
        } catch (error) {
            showMessage(error.message || 'Camera scanning failed. Try another camera or upload a QR image.', 'warning');
        }
        if (scanning) requestAnimationFrame(scanFrames);
    };

    const cameraErrorMessage = error => {
        if (error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError') {
            return 'Camera permission was denied. Allow camera access in browser settings and retry.';
        }
        if (error.name === 'SecurityError') {
            return 'Camera access is blocked. Use HTTPS and allow camera access in browser settings.';
        }
        if (error.name === 'NotFoundError' || error.name === 'DevicesNotFoundError') {
            return 'No camera is available on this device.';
        }
        if (
            error.name === 'NotReadableError'
            || error.name === 'TrackStartError'
            || error.name === 'AbortError'
        ) {
            return 'The camera is already in use or unavailable. Close other camera apps and retry.';
        }
        if (error.name === 'OverconstrainedError') {
            return 'That camera is unavailable. Select another camera and retry.';
        }
        return 'Could not open the camera. Check browser support and camera permissions, then retry.';
    };

    const startCamera = async () => {
        if (!window.isSecureContext) {
            showMessage('HTTPS is required for camera access. Open this site using its secure HTTPS address.', 'warning');
            return;
        }
        if (!hasQrDecoder()) {
            showMessage('This browser cannot decode QR codes. Use a current Chrome or Edge browser, or upload a QR image after the decoder loads.', 'warning');
            return;
        }
        if (!mediaDevices || typeof mediaDevices.getUserMedia !== 'function') {
            showMessage('Camera access is unavailable in this browser. Upload a QR image or use current Chrome or Edge over HTTPS.', 'warning');
            return;
        }

        stopCamera();
        try {
            const deviceId = cameraSelect.value;
            stream = await mediaDevices.getUserMedia({
                audio: false,
                video: deviceId
                    ? { deviceId: { exact: deviceId } }
                    : { facingMode: { ideal: 'environment' } }
            });
            video.srcObject = stream;
            await video.play();

            if (typeof mediaDevices.enumerateDevices === 'function') {
                try {
                    const devices = await mediaDevices.enumerateDevices();
                    const cameras = devices.filter(device => device.kind === 'videoinput');
                    const selected = cameraSelect.value;
                    cameraSelect.replaceChildren(new Option('Rear camera (default)', ''));
                    cameras.forEach((camera, index) => {
                        const option = new Option(
                            camera.label || `Camera ${index + 1}`,
                            camera.deviceId,
                        );
                        cameraSelect.add(option);
                    });
                    if (selected && cameras.some(camera => camera.deviceId === selected)) {
                        cameraSelect.value = selected;
                    } else {
                        const rearCamera = cameras.find(
                            camera => /back|rear|environment/i.test(camera.label)
                        );
                        if (rearCamera) cameraSelect.value = rearCamera.deviceId;
                    }
                } catch {
                    showMessage('Camera ready. Camera selection is unavailable in this browser.', 'info');
                }
            }

            scanning = true;
            showMessage('Camera ready. Point it at the QR code.', 'info');
            requestAnimationFrame(scanFrames);
        } catch (error) {
            stopCamera();
            showMessage(cameraErrorMessage(error), 'danger');
        }
    };

    startButton.addEventListener('click', startCamera);
    cameraSelect.addEventListener('change', startCamera);
    uploadInput.addEventListener('change', async () => {
        const file = uploadInput.files && uploadInput.files[0];
        if (!file) return;
        if (!hasQrDecoder()) {
            showMessage('QR image decoding is unavailable. Use a current Chrome or Edge browser and try again.', 'warning');
            return;
        }
        if (file.size > 10 * 1024 * 1024) {
            showMessage('Choose a QR image smaller than 10 MB.', 'warning');
            return;
        }

        let image;
        let objectUrl;
        try {
            if (typeof createImageBitmap === 'function') {
                image = await createImageBitmap(file);
            } else {
                objectUrl = URL.createObjectURL(file);
                image = new Image();
                image.src = objectUrl;
                await image.decode();
            }
            const rawValue = await decodeQr(image);
            if (!rawValue) {
                showMessage('No QR code was found in that image. Choose a clearer image.', 'warning');
                return;
            }
            await handleCode(rawValue);
        } catch (error) {
            showMessage(error.message || 'The QR image could not be read. Choose a PNG, JPG, or WebP image.', 'danger');
        } finally {
            if (image && typeof image.close === 'function') image.close();
            if (objectUrl) URL.revokeObjectURL(objectUrl);
            uploadInput.value = '';
        }
    });

    if (!window.isSecureContext) {
        showMessage('HTTPS is required for camera access. You can still upload a QR image if a decoder is available.', 'warning');
    } else if (!hasQrDecoder()) {
        showMessage('QR decoding is unsupported or unavailable. Use a current Chrome or Edge browser.', 'warning');
    } else if (!mediaDevices || typeof mediaDevices.getUserMedia !== 'function') {
        showMessage('Camera access is unavailable. You can still upload a QR image.', 'warning');
    } else {
        showMessage('Tap Start camera to grant permission and scan a QR code.', 'info');
    }

    window.addEventListener('pagehide', stopCamera);
})();
