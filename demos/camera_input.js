// 预览和设备列表只在当前浏览器中使用，切换设备不会上传视频。
export default function ({ parentElement, data, setStateValue }) {
    const find = selector => parentElement.querySelector(selector)
    const video = find("video")
    // 识别按钮和其他控件会触发 Streamlit 重绘，不要重新请求已在使用的设备。
    if (video.cleanupCamera) return video.cleanupCamera

    const devices = navigator.mediaDevices
    const select = find("#device")
    const refresh = find("#refresh")
    const action = find("#action")
    const stop = find("#stop")
    const status = find('[role="status"]')
    if (!devices?.getUserMedia || !devices.enumerateDevices) {
        status.textContent = "当前页面不能访问摄像头，请使用 localhost 或 HTTPS，或改用本地上传。"
        refresh.disabled = true
        return
    }

    let captured = data.captured
    let request = 0
    let listing = 0

    function release() {
        request++
        video.srcObject?.getTracks().forEach(track => track.stop())
        video.srcObject = null
        video.hidden = true
        stop.hidden = true
    }

    function idle(message) {
        release()
        status.textContent = message
        action.textContent = captured ? "重拍" : "打开摄像头"
        action.disabled = false
    }

    async function listDevices() {
        const current = ++listing
        try {
            const all = await devices.enumerateDevices()
            if (current !== listing) return
            const cameras = all.filter(d => d.kind === "videoinput" && d.deviceId)
            const active = video.srcObject?.getVideoTracks()[0]?.getSettings().deviceId
            const selected = active || select.value
            const options = cameras.map((d, i) => new Option(
                (i + 1) + " · " + (d.label || "摄像头"), d.deviceId
            ))
            select.replaceChildren(...options)
            if (!options.length) select.add(new Option("系统默认摄像头", ""))
            select.disabled = !options.length
            if (cameras.some(d => d.deviceId === selected)) {
                select.value = selected
            } else if (active && cameras.length) {
                idle("当前摄像头已断开，请重新选择设备。")
            }
        } catch {
            if (current === listing) status.textContent = "无法读取设备列表，请检查权限后刷新设备。"
        }
    }

    async function openCamera() {
        release()
        const current = request
        const id = select.value
        if (captured) {
            captured = false
            setStateValue("photo", "")
        }
        action.disabled = true
        stop.hidden = false
        status.textContent = "正在打开摄像头，请允许浏览器访问。"
        const constraints = { width: { ideal: 1280 }, height: { ideal: 720 } }
        if (id) constraints.deviceId = { exact: id }
        try {
            const stream = await devices.getUserMedia({ video: constraints, audio: false })
            // 用户可能已切换设备或离开页面，迟到的授权结果也要释放。
            if (current !== request) {
                stream.getTracks().forEach(track => track.stop())
                return
            }
            const track = stream.getVideoTracks()[0]
            video.srcObject = stream
            track.onended = () => {
                if (current === request) idle("摄像头已断开，请刷新设备或重新打开。")
            }
            video.hidden = false
            await video.play()
            if (current !== request) return
            status.textContent = "实时预览 · " + video.videoWidth + " × " + video.videoHeight
            action.textContent = "拍照"
            action.disabled = false
            // 获得权限后浏览器才会提供完整设备名。
            listDevices()
        } catch (error) {
            if (current !== request) return
            const messages = {
                NotAllowedError: "摄像头权限被拒绝，请在浏览器中允许访问后重试。",
                NotFoundError: "未找到摄像头，请连接设备后刷新。",
                OverconstrainedError: "所选摄像头不可用，请选择其他设备。",
                NotReadableError: "摄像头可能被占用，请关闭占用程序或切换设备。"
            }
            idle(messages[error.name] || "无法打开摄像头，请重试或改用本地上传。")
            listDevices()
        }
    }

    action.onclick = () => {
        if (!video.srcObject) return openCamera()
        if (video.readyState < 2) {
            status.textContent = "尚未收到画面，请稍后再拍。"
            return
        }
        const canvas = document.createElement("canvas")
        canvas.width = video.videoWidth
        canvas.height = video.videoHeight
        canvas.getContext("2d").drawImage(video, 0, 0)
        const jpeg = canvas.toDataURL("image/jpeg", 0.94).split(",")[1]
        captured = true
        idle("已拍照，摄像头已关闭。")
        setStateValue("photo", jpeg)
    }
    select.onchange = openCamera
    refresh.onclick = listDevices
    stop.onclick = () => idle("摄像头已关闭。")
    devices.addEventListener("devicechange", listDevices)
    window.addEventListener("pagehide", release)
    listDevices()
    if (captured) idle("已拍照，摄像头已关闭。")
    else openCamera()

    video.cleanupCamera = () => {
        release()
        listing++
        devices.removeEventListener("devicechange", listDevices)
        window.removeEventListener("pagehide", release)
        delete video.cleanupCamera
    }
    return video.cleanupCamera
}
