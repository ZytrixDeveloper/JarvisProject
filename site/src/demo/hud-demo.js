/* Plays Jarvis for the website demo: same HUD, scripted answers, sample data. */
(() => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const emit = (type, data = {}) => window.hud?.on({ type, ...data });
  const tellPage = (msg) => parent !== window && parent.postMessage(msg, location.origin);
  let run = 0, sound = false, answer = null, started = false;

  function screenshot() {  // a made-up screen: a code editor with a mistake in it
    const c = Object.assign(document.createElement("canvas"), { width: 640, height: 400 }), x = c.getContext("2d");
    x.fillStyle = "#10151c"; x.fillRect(0, 0, 640, 400);
    x.fillStyle = "#1a222d"; x.fillRect(0, 0, 640, 30); x.fillRect(0, 30, 120, 370);
    ["#ff5f57", "#febc2e", "#28c840"].forEach((f, i) => { x.fillStyle = f; x.beginPath(); x.arc(18 + i * 18, 15, 5, 0, 7); x.fill(); });
    x.font = "15px Consolas, monospace";
    ["local part = script.Parent", "", "part.Touched:Connect(function(hit)", "  local player = game.Players", "    :GetPlayerFromCharacter(hit.Parent", "  if player then", "    player.leaderstats.Coins.Value += 1", "  end", "end)"].forEach((t, i) => {
      x.fillStyle = "#4b5a6b"; x.fillText(String(i + 8), 134, 66 + i * 27); x.fillStyle = i === 4 ? "#ffb4b4" : "#b9d4e6"; x.fillText(t, 170, 66 + i * 27);
    });
    x.fillStyle = "rgba(255,77,94,.18)"; x.fillRect(124, 156, 516, 26);
    x.fillStyle = "#ff6b7a"; x.fillRect(0, 368, 640, 32); x.fillStyle = "#fff"; x.fillText("12: Expected ')' to close '('", 14, 389);
    return c.toDataURL("image/jpeg", .85).split(",")[1];
  }

  async function reply(text, id, lang = "en-GB") {
    emit("state", { state: "speaking" });
    const env = Array.from({ length: Math.ceil(text.length * 1.25) }, (_, i) => .35 + .6 * Math.abs(Math.sin(i * .9) * Math.sin(i * .31)));
    emit("speak", { env });
    if (sound && window.speechSynthesis) {
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang; u.rate = 1.02;
      u.voice = speechSynthesis.getVoices().find((v) => v.lang.startsWith(lang) && /ryan|george|daniel|male/i.test(v.name)) || speechSynthesis.getVoices().find((v) => v.lang.startsWith(lang)) || null;
      speechSynthesis.cancel(); speechSynthesis.speak(u);
    }
    for (const word of text.split(/(?<= )/)) { if (id !== run) return; emit("reply_delta", { text: word }); await wait(65); }
    emit("reply", { text });
    await wait(500);
  }
  async function tool(name, args, result, id, ms = 750) {
    if (id !== run) return;
    emit("tool", { name, args, state: "run" }); await wait(ms); emit("tool", { name, args, state: "ok", result });
  }

  const SKILLS = [
    [/screen|obrazovk/i, async (id) => {
      emit("state", { state: "scanning" }); emit("capture", { kind: "screen", img: screenshot() });
      await tool("look_at_screen", { question: "What's on the screen?" }, "ok", id, 1700);
      await reply("You're writing a Roblox script, sir. Line 12 is missing a closing bracket.", id);
    }],
    [/play|music|lo-?fi|song|pusti|hudb/i, async (id) => {
      await tool("play_youtube", { query: "lo-fi beats" }, "ok", id);
      emit("now_playing", { app: "YouTube", title: "Lo-fi beats to study to", artist: "Sample track", playing: true, position: 4, duration: 214 });
      await reply("Lo-fi beats, coming up.", id);
    }],
    [/delete|remove|vymaz|zmaz/i, async (id) => {
      answer = null;
      emit("state", { state: "confirm" });
      emit("confirm", { id: "demo", text: "Send Desktop\\holiday photos to the Recycle Bin?", timeout: 0, voice: true });
      await wait(900); emit("confirm_timer", { id: "demo", timeout: 25 });
      for (let i = 0; i < 250 && answer === null && id === run; i++) await wait(100);
      emit("confirm_done", { id: "demo", yes: !!answer });
      if (id !== run) return;
      if (answer) { await tool("delete_file", { path: "Desktop\\holiday photos" }, "ok", id); await reply("Done. They're in the Recycle Bin if you change your mind.", id); }
      else await reply("Very well, sir. Nothing was touched.", id);
    }],
    [/počas|pocas|weather/i, async (id, text) => {
      const sk = /počas|pocas/i.test(text);
      await tool("get_weather", { city: "London" }, "ok", id);
      emit("weather", { text: "London: light rain, 9°C (feels 7°C)" });
      await (sk ? reply("V Londýne slabo prší a je deväť stupňov. Vezmite si dáždnik.", id, "sk") : reply("Light rain in London and nine degrees. I'd take the umbrella.", id));
    }],
    [/design|3d|drone|car|castle|rocket|robot|house|navrhni/i, async (id, text) => {
      const name = (/drone|car|castle|rocket|robot|house/i.exec(text) || ["drone"])[0].toLowerCase();
      emit("state", { state: "scanning" });
      await tool("design_3d", { project: `a ${name}` }, "ok", id, 1100);
      tellPage({ lab: name });
      await reply(`Your ${name} is ready in the 3D Lab, just below.`, id);
    }],
    [/remind|timer|pripome/i, async (id) => { await tool("set_reminder", { time: "18:30", message: "call mum" }, "ok", id); await reply("I'll remind you at half past six, sir.", id); }],
    [/open|otvor|launch/i, async (id, text) => { const app = (text.match(/(?:open|otvor|launch)\s+(.{1,24})/i) || [, "Chrome"])[1]; await tool("open_app", { name: app }, "ok", id); await reply(`${app[0].toUpperCase() + app.slice(1)} is open.`, id); }],
    [/news/i, async (id) => { await tool("get_news", { topic: "technology" }, "ok", id); await reply("In the app, this opens the News Hub with live TV and the latest headlines.", id); }],
    [/status|cpu|diagnos/i, async (id) => { await tool("system_status", {}, "ok", id); await reply("Everything is running smoothly, sir.", id); }],
    [/hello|hey|hi\b|ahoj|who are you/i, async (id) => { await reply("Good to see you. What can I do?", id); }],
  ];

  async function say(text) {
    const id = ++run;
    emit("confirm_done", { id: "demo", yes: false }); document.getElementById("toast")?.classList.remove("show");
    window.speechSynthesis?.cancel();
    emit("speak_end");
    emit("heard", { text }); emit("state", { state: "thinking" });
    await wait(650);
    const skill = SKILLS.find(([re]) => re.test(text));
    if (skill) await skill[1](id, text);
    else await reply("This demo only knows a few tricks. On your own PC you can ask me anything.", id);
    if (id === run) { emit("speak_end"); emit("state", { state: "idle" }); tellPage({ done: true }); }
  }

  async function start() {
    if (started) return;
    started = true;
    const steps = [["core", "Core systems", window.READY.version], ["ollama", "Neural core (Ollama)", ""], ["model", "AI model qwen3-vl:4b", "Loaded"], ["mic", "Microphone", ""], ["stt", "Speech recognition", "small"], ["wake", 'Wake word "Hey Jarvis"', ""]];
    let cpu = 24, gpu = 31;
    const stats = () => { cpu = Math.max(8, Math.min(70, cpu + Math.random() * 16 - 8)); gpu = Math.max(12, Math.min(80, gpu + Math.random() * 14 - 7)); emit("stats", { cpu: Math.round(cpu), ram: 58, gpu: Math.round(gpu), battery: 92, plugged: true, vram: "3.9/8 GB", disk: 41, uptime: "2h 14m" }); };
    stats(); setInterval(stats, 2000);
    emit("weather", { text: "London: light rain, 9°C (feels 7°C)" });
    emit("news", { topic: "", items: ["Your headlines appear here", "Live TV opens in the News Hub", "Ask for any topic you like"].map((title) => ({ title, source: "Sample feed", age: "just now", url: "" })) });
    for (const [key, label, detail] of steps) { emit("boot", { key, label, status: "run" }); await wait(230); emit("boot", { key, label, status: "ok", detail }); }
    emit("ready");
    if (run === 0) { const id = ++run; await reply("Good evening. All systems are online.", id); if (id === run) { emit("speak_end"); emit("state", { state: "idle" }); } }
  }

  const answers = { ready: () => window.READY, list_cameras: () => ["Webcam"], share_targets: () => [{ id: "m1", name: "Whole screen" }], share_screen: () => "Screen sharing works in the installed Jarvis.", save_settings: (v) => ({ settings: Object.assign(window.READY.settings, v), warning: "" }) };
  const actions = {
    send_text: (t) => { say(t); }, confirm_answer: (_, yes) => { answer = yes; },
    stop_speaking: () => { run++; answer = false; window.speechSynthesis?.cancel(); emit("confirm_done", { yes: false }); emit("speak_end"); emit("state", { state: "idle" }); },
    mic: () => emit("notice", { text: "In the app, I'd be listening now. Here, please type." }),
    set_mic: (on) => emit("mic", { on }), open_lab: () => tellPage({ lab: "car" }),
    media: () => emit("notice", { text: "Controls Spotify, YouTube and more in the app" }),
    camera_live: (on) => on && emit("camera_frame", { error: "The webcam view only works in the app." }),
  };
  const quiet = "Works in the installed app";
  window.pywebview = { api: new Proxy({}, { get: (_, name) => async (...args) => {
    if (answers[name]) return answers[name](...args);
    if (actions[name]) return void actions[name](...args);
    if (!["then", "new_conversation"].includes(name)) emit("notice", { text: quiet });
    return null;
  } }) };

  addEventListener("message", (e) => {
    if (e.origin !== location.origin) return;
    if (e.data.start) start();
    if (e.data.sound !== undefined) { sound = e.data.sound; if (!sound) window.speechSynthesis?.cancel(); }
    if (e.data.say) { start(); say(e.data.say); }
  });
  addEventListener("load", () => { tellPage({ ready: "hud" }); if (parent === window) start(); });
})();
