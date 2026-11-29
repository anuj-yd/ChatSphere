(() => {
  const formatTime = (seconds) => {
    if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
    const whole = Math.floor(seconds);
    return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
  };

  window.enhanceAudioPlayer = (audio) => {
    if (!audio || audio.dataset.enhanced) return;
    audio.dataset.enhanced = "true";
    const player = document.createElement("div");
    player.className = "audio-player";
    const play = document.createElement("button");
    play.type = "button"; play.className = "audio-play";
    play.setAttribute("aria-label", "Play audio message");
    play.textContent = "▶";
    const track = document.createElement("div"); track.className = "audio-track";
    const bars = document.createElement("div"); bars.className = "audio-waveform"; bars.setAttribute("aria-hidden", "true");
    const barElements = [];
    for (let i = 0; i < 38; i++) {
      const bar = document.createElement("span");
      bar.style.height = "5px";
      bars.append(bar); barElements.push(bar);
    }
    const seek = document.createElement("input");
    seek.type = "range"; seek.min = "0"; seek.max = "1000"; seek.value = "0";
    seek.className = "audio-seek"; seek.setAttribute("aria-label", "Seek audio message");
    const time = document.createElement("span"); time.className = "audio-time"; time.textContent = "0:00";
    const error = document.createElement("span"); error.className = "audio-error"; error.setAttribute("role", "status");
    const speed = document.createElement("button");
    speed.type = "button"; speed.className = "audio-speed";
    const speeds = [1, 1.5, 2];
    function updateSpeed() {
      speed.textContent = `${audio.playbackRate}×`;
      speed.setAttribute("aria-label", `Playback speed ${audio.playbackRate} times. Change speed`);
      speed.title = "Change playback speed";
    }
    speed.addEventListener("click", () => {
      const current = speeds.indexOf(audio.playbackRate);
      audio.playbackRate = speeds[(current + 1) % speeds.length];
      updateSpeed();
    });
    audio.addEventListener("ratechange", updateSpeed);
    updateSpeed();
    track.append(bars, seek, time); player.append(play, track, speed, error);
    audio.before(player); audio.hidden = true; audio.controls = false;

    let waveformRequested = false;
    async function loadWaveform() {
      if (waveformRequested) return;
      waveformRequested = true;
      const Context = window.AudioContext || window.webkitAudioContext;
      if (!Context) return;
      let context;
      try {
        const response = await fetch(audio.src, {credentials: "same-origin"});
        if (!response.ok) return;
        const buffer = await response.arrayBuffer();
        context = new Context();
        const decoded = await context.decodeAudioData(buffer);
        const samples = decoded.getChannelData(0);
        const width = Math.max(1, Math.floor(samples.length / barElements.length));
        const peaks = barElements.map((_, index) => {
          let peak = 0;
          for (let j = index * width; j < Math.min((index + 1) * width, samples.length); j++) peak = Math.max(peak, Math.abs(samples[j]));
          return peak;
        });
        const max = Math.max(...peaks, .01);
        peaks.forEach((peak, index) => { barElements[index].style.height = `${Math.max(4, Math.round(peak / max * 28))}px`; });
      } catch (_) {
        // Native playback remains available if waveform decoding is unsupported.
      } finally { if (context) context.close(); }
    }
    function update() {
      const duration = audio.duration;
      const progress = Number.isFinite(duration) && duration > 0 ? audio.currentTime / duration : 0;
      seek.value = String(Math.round(progress * 1000));
      seek.setAttribute("aria-valuetext", `${formatTime(audio.currentTime)} of ${formatTime(duration)}`);
      barElements.forEach((bar, index) => bar.classList.toggle("played", index / barElements.length < progress));
      time.textContent = audio.currentTime > 0 ? formatTime(audio.currentTime) : formatTime(duration);
    }
    play.addEventListener("click", async () => {
      if (audio.paused) {
        try { await audio.play(); error.textContent = ""; loadWaveform(); }
        catch (_) { error.textContent = "Unable to play this audio."; }
      } else audio.pause();
    });
    seek.addEventListener("input", () => {
      if (Number.isFinite(audio.duration) && audio.duration > 0) audio.currentTime = audio.duration * Number(seek.value) / 1000;
    });
    audio.addEventListener("play", () => { play.textContent = "❚❚"; play.setAttribute("aria-label", "Pause audio message"); });
    audio.addEventListener("pause", () => { play.textContent = "▶"; play.setAttribute("aria-label", "Play audio message"); });
    audio.addEventListener("timeupdate", update);
    audio.addEventListener("loadedmetadata", update);
    audio.addEventListener("durationchange", update);
    audio.addEventListener("ended", update);
    audio.addEventListener("error", () => { error.textContent = "Unable to load this audio."; });
    update();
  };

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("audio.message-audio").forEach(window.enhanceAudioPlayer);
  });
})();
