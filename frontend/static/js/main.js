// frontend/static/js/main.js
document.addEventListener("DOMContentLoaded", function(){
  // Auth pages
  const loginBtn = document.getElementById("loginBtn");
  if (loginBtn){
    loginBtn.onclick = async () => {
      const username = document.getElementById("username").value;
      const password = document.getElementById("password").value;
      const res = await fetch('/api/login', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({username, password})
      });
      const j = await res.json();
      if (j.ok) location.href = "/dashboard";
      else document.getElementById("loginMsg").innerText = j.error || "Login failed";
    };
  }

  const signupBtn = document.getElementById("signupBtn");
  if (signupBtn){
    signupBtn.onclick = async () => {
      const username = document.getElementById("su_username").value;
      const password = document.getElementById("su_password").value;
      if (!username || !password) return document.getElementById("signupMsg").innerText = "Fill fields";
      const res = await fetch('/api/signup', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({username, password})
      });
      const j = await res.json();
      if (j.ok) { location.href = "/login"; }
      else document.getElementById("signupMsg").innerText = j.error || "Signup failed";
    };
  }

  // Dashboard logic
  const startBtn = document.getElementById("startBtn");
  const captureNow = document.getElementById("captureNow");
  const video = document.getElementById("video");
  const overlay = document.getElementById("overlay");
  const statusLine = document.getElementById("statusLine");
  const metersPerPixelInput = document.getElementById("metersPerPixel");
  const capturesList = document.getElementById("capturesList");
  const logoutBtn = document.getElementById("logoutBtn");

  if (logoutBtn){
    logoutBtn.onclick = async () => {
      await fetch('/api/logout', {method:'POST'});
      location.href = "/login";
    };
  }

  let stream = null;
  let capturing = false;
  let captureInterval = null;
  let lastCaptureTime = null;

  function setStatus(t){
    if (statusLine) statusLine.innerText = "Status: " + t;
  }

  async function fetchCaptures(){
    if (!capturesList) return;
    const res = await fetch('/api/my_captures');
    if (!res.ok) return;
    const arr = await res.json();
    capturesList.innerHTML = "";
    arr.forEach(r => {
      const div = document.createElement("div");
      div.className = "capture-item";
      div.innerHTML = `
        <img src="${r.image_url}" />
        <div>
          <div><strong>${r.speed_estimate_kmph !== null ? r.speed_estimate_kmph + " km/h" : "N/A"}</strong></div>
          <div class="muted">${new Date(r.created_at).toLocaleString()}</div>
          <div class="muted">${(r.result_text||"").slice(0,80)}</div>
        </div>
      `;
      capturesList.appendChild(div);
    });
  }

  async function startCamera(){
    try {
      stream = await navigator.mediaDevices.getUserMedia({video: { width: 1280, height: 720 }, audio: false});
      video.srcObject = stream;
      await video.play();
      overlay.width = video.videoWidth;
      overlay.height = video.videoHeight;
      setStatus("camera started");
      capturing = true;
      lastCaptureTime = Date.now()/1000;
      captureInterval = setInterval(captureFrameAndSend, 2000); // every 2 seconds
      fetchCaptures();
    } catch (e) {
      setStatus("Camera error: " + e.message);
    }
  }

  async function captureFrameAndSend(){
    if (!video || video.readyState < 2) return;
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const dataUrl = canvas.toDataURL('image/jpeg', 0.8);
    const ts = Date.now()/1000;
    const metersPerPixel = parseFloat(metersPerPixelInput.value || 0.05);

    setStatus("sending frame...");
    try {
      const res = await fetch('/api/upload_frame', {
        method:'POST',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ image_b64: dataUrl, timestamp: ts, meters_per_pixel: metersPerPixel })
      });
      const j = await res.json();
      if (j.error) {
        setStatus("Error: " + j.error);
        return;
      }
      setStatus("Processed: speed " + (j.speed_kmph !== null ? j.speed_kmph + " km/h" : "N/A"));
      drawOverlay(j.bounding_boxes || [], j.detected_vehicle);
      fetchCaptures();
    } catch (e) {
      setStatus("Network error");
    }
  }

  function drawOverlay(boxes, vehicleDetected){
    const ctx = overlay.getContext('2d');
    overlay.width = video.videoWidth;
    overlay.height = video.videoHeight;
    ctx.clearRect(0,0,overlay.width,overlay.height);
    if (!boxes || boxes.length == 0){
      // draw subtle "no vehicle" indicator
      ctx.font = "22px Inter, sans-serif";
      ctx.fillStyle = "rgba(255,255,255,0.6)";
      ctx.fillText("No vehicle detected", 16, 46);
      return;
    }
    ctx.lineWidth = 3;
    ctx.strokeStyle = "rgb(6,182,212)";
    ctx.fillStyle = "rgba(6,182,212,0.12)";
    boxes.forEach(b => {
      // attempt interpret box
      let x=0,y=0,w=0,h=0;
      if (Array.isArray(b) && b.length>=4){
        // assume xmin,ymin,xmax,ymax
        x = b[0]; y = b[1]; w = b[2]-b[0]; h = b[3]-b[1];
      } else if (b.x !== undefined){
        x = b.x; y = b.y; w = b.w || b.width || 100; h = b.h || b.height || 60;
      } else {
        return;
      }
      ctx.fillRect(x,y,w,h);
      ctx.strokeRect(x,y,w,h);
    });
    // subtle pulse if vehicle
    if (vehicleDetected) overlay.classList.add("blink");
    else overlay.classList.remove("blink");
  }

  if (startBtn) startBtn.onclick = () => startCamera();
  if (captureNow) captureNow.onclick = () => captureFrameAndSend();

  // If on dashboard, attempt to start camera automatically
  if (window.location.pathname === "/dashboard"){
    // optional auto start
    //startCamera();
  }

});
