"use client";
/* eslint-disable jsx-a11y/media-has-caption -- catalog music has no speech captions */

import type { CSSProperties, FormEvent } from "react";
import { useEffect, useMemo, useRef, useState } from "react";

type Track = {
  track_id: string;
  title: string;
  artist: string;
  duration_seconds: number;
  genres: string[];
  tags: string[];
  album?: string | null;
  artwork_url?: string | null;
};

type RankedTrack = {
  track: Track;
  score: number;
  score_components: { semantic: number };
};

type SpeechItem = {
  text: string;
  uri: string | null;
  remote: boolean;
};

type PlaybackQueueItem = {
  kind: "speech" | "track";
  track?: RankedTrack | null;
  speech?: SpeechItem | null;
};

type MusicIntent = {
  moods: string[];
  genres: string[];
  instruments: string[];
  scene: string | null;
  energy_start: number;
  energy_end: number;
};

type RadioResponse = {
  session_id: string;
  intent: MusicIntent;
  context: {
    period: string;
    weather?: { location: string; description: string; temperature_c: number } | null;
  } | null;
  plan: {
    opening_script: string;
    planner: string;
    segments: Array<{ title: string; music_prompt: string; duration_minutes: number }>;
  } | null;
  queue: RankedTrack[];
  playback_queue: PlaybackQueueItem[];
};

type ProviderStatus = {
  local: { configured: boolean };
  netease: { configured: boolean; authenticated: boolean; error?: string };
};

const quickPrompts = [
  "安静专注的轻电子",
  "放松的原声民谣吉他",
  "有力量的摇滚，逐渐升温",
];

function apiBase(): string {
  if (typeof window === "undefined") return "http://127.0.0.1:8000";
  const host = window.location.hostname === "localhost" ? "127.0.0.1" : window.location.hostname;
  return `http://${host}:8000`;
}

function formatTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const minutes = Math.floor(seconds / 60);
  return `${minutes}:${Math.floor(seconds % 60).toString().padStart(2, "0")}`;
}

function hueFor(trackId: string): number {
  return [...trackId].reduce((sum, char) => sum + char.charCodeAt(0), 0) % 360;
}

export default function Home() {
  const audioRef = useRef<HTMLAudioElement>(null);
  const djAudioRef = useRef<HTMLAudioElement | null>(null);
  const djPlaybackToken = useRef(0);
  const transitionSpeechRef = useRef<Map<number, SpeechItem>>(new Map());
  const programTrackPosition = useRef(0);
  const resumeAfterFeedback = useRef(false);
  const pendingFeedback = useRef<{ key: string; eventId: string } | null>(null);
  const [query, setQuery] = useState(
    "今晚写代码，想听安静专注的电子音乐，后面慢慢有精神",
  );
  const [instruction, setInstruction] = useState("");
  const [userId] = useState(() => {
    if (typeof window === "undefined") return "web-listener";
    const stored = window.localStorage.getItem("museradio-user-id");
    if (stored) return stored;
    const created = `web-${crypto.randomUUID().slice(0, 12)}`;
    window.localStorage.setItem("museradio-user-id", created);
    return created;
  });
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [intent, setIntent] = useState<MusicIntent | null>(null);
  const [context, setContext] = useState<RadioResponse["context"]>(null);
  const [plan, setPlan] = useState<RadioResponse["plan"]>(null);
  const [queue, setQueue] = useState<RankedTrack[]>([]);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isDjSpeaking, setIsDjSpeaking] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [duration, setDuration] = useState(0);
  const [isLoading, setIsLoading] = useState(false);
  const [isUpdating, setIsUpdating] = useState(false);
  const [isConnected, setIsConnected] = useState(false);
  const [providerStatus, setProviderStatus] = useState<ProviderStatus | null>(null);
  const [isSyncingTaste, setIsSyncingTaste] = useState(false);
  const [syncMessage, setSyncMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [likedTrackIds, setLikedTrackIds] = useState<Set<string>>(() => new Set());

  const current = queue[0] ?? null;
  const currentTrackId = current?.track.track_id;
  const audioUrl = current
    ? `${apiBase()}/v1/tracks/${encodeURIComponent(current.track.track_id)}/audio`
    : undefined;
  const intentTags = useMemo(() => {
    if (!intent) return [];
    return [...intent.moods, ...intent.genres, ...intent.instruments, ...(intent.scene ? [intent.scene] : [])];
  }, [intent]);

  useEffect(() => {
    fetch(`${apiBase()}/health`)
      .then((response) => setIsConnected(response.ok))
      .catch(() => setIsConnected(false));
    fetch(`${apiBase()}/v1/providers`)
      .then(async (response) => {
        if (response.ok) setProviderStatus((await response.json()) as ProviderStatus);
      })
      .catch(() => setProviderStatus(null));
  }, []);

  useEffect(() => () => {
    djPlaybackToken.current += 1;
    djAudioRef.current?.pause();
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  }, []);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio || !currentTrackId) return;
    audio.load();
    if (resumeAfterFeedback.current) {
      resumeAfterFeedback.current = false;
      audio.play().then(() => setIsPlaying(true)).catch(() => setIsPlaying(false));
    }
  }, [currentTrackId]);

  function installQueue(nextQueue: RankedTrack[], keepPlaying: boolean) {
    resumeAfterFeedback.current = keepPlaying;
    setElapsed(0);
    setDuration(nextQueue[0]?.track.duration_seconds ?? 0);
    setIsPlaying(false);
    setQueue(nextQueue);
  }

  function stopDjSpeech() {
    djPlaybackToken.current += 1;
    djAudioRef.current?.pause();
    djAudioRef.current = null;
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    setIsDjSpeaking(false);
  }

  async function startMusicAfterDj(token: number) {
    if (token !== djPlaybackToken.current) return;
    setIsDjSpeaking(false);
    const audio = audioRef.current;
    if (!audio) return;
    try {
      audio.load();
      await audio.play();
      setIsPlaying(true);
    } catch {
      setIsPlaying(false);
      setError("DJ 串词已结束，请点击播放按钮开始音乐。");
    }
  }

  function configureProgramQueue(items: PlaybackQueueItem[]): SpeechItem | null {
    const transitions = new Map<number, SpeechItem>();
    let trackPosition = 0;
    let opening: SpeechItem | null = null;
    for (const item of items) {
      if (item.kind === "track") {
        trackPosition += 1;
      } else if (item.speech?.text) {
        if (trackPosition === 0 && opening === null) opening = item.speech;
        else transitions.set(trackPosition, item.speech);
      }
    }
    transitionSpeechRef.current = transitions;
    programTrackPosition.current = 0;
    return opening;
  }

  async function playDjSpeech(speech: SpeechItem | null) {
    stopDjSpeech();
    const token = djPlaybackToken.current;
    if (!speech?.text) {
      await startMusicAfterDj(token);
      return;
    }
    setIsDjSpeaking(true);

    let fallbackStarted = false;
    const speakInBrowser = () => {
      if (fallbackStarted) return;
      fallbackStarted = true;
      if (!("speechSynthesis" in window) || token !== djPlaybackToken.current) {
        void startMusicAfterDj(token);
        return;
      }
      const utterance = new SpeechSynthesisUtterance(speech.text);
      utterance.lang = "zh-CN";
      utterance.onend = () => void startMusicAfterDj(token);
      utterance.onerror = () => void startMusicAfterDj(token);
      window.speechSynthesis.speak(utterance);
    };

    if (speech.uri) {
      const source = speech.uri.startsWith("http") ? speech.uri : `${apiBase()}${speech.uri}`;
      const djAudio = new Audio(source);
      djAudioRef.current = djAudio;
      djAudio.onended = () => void startMusicAfterDj(token);
      djAudio.onerror = speakInBrowser;
      try {
        await djAudio.play();
        return;
      } catch {
        speakInBrowser();
        return;
      }
    }
    speakInBrowser();
  }

  async function requestRadio(event?: FormEvent) {
    event?.preventDefault();
    if (!query.trim()) return;
    setIsLoading(true);
    setError(null);
    try {
      const response = await fetch(`${apiBase()}/v1/radio`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ user_id: userId, query: query.trim(), length: 8 }),
      });
      if (!response.ok) throw new Error(`建台失败（${response.status}）`);
      const result = (await response.json()) as RadioResponse;
      pendingFeedback.current = null;
      setSessionId(result.session_id);
      setIntent(result.intent);
      setContext(result.context);
      setPlan(result.plan);
      setLikedTrackIds(new Set());
      const opening = configureProgramQueue(result.playback_queue);
      installQueue(result.queue, false);
      void playDjSpeech(opening);
      setIsConnected(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "无法连接 MuseRadio API");
      setIsConnected(false);
    } finally {
      setIsLoading(false);
    }
  }

  async function updateInstruction(event: FormEvent) {
    event.preventDefault();
    if (!sessionId || !instruction.trim() || isUpdating) return;
    setIsUpdating(true);
    setError(null);
    try {
      const response = await fetch(`${apiBase()}/v1/sessions/${sessionId}/instructions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ instruction: instruction.trim(), length: 8 }),
      });
      if (!response.ok) throw new Error(`调整节目失败（${response.status}）`);
      const result = (await response.json()) as RadioResponse;
      setIntent(result.intent);
      setContext(result.context);
      setPlan(result.plan);
      configureProgramQueue(result.playback_queue);
      installQueue(result.queue, isPlaying);
      setInstruction("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "实时指令提交失败");
    } finally {
      setIsUpdating(false);
    }
  }

  async function syncNeteaseTaste() {
    if (!providerStatus?.netease.authenticated || isSyncingTaste) return;
    setIsSyncingTaste(true);
    setSyncMessage(null);
    setError(null);
    try {
      const response = await fetch(
        `${apiBase()}/v1/users/${encodeURIComponent(userId)}/providers/netease/import`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ limit: 1000, history_limit: 1000 }),
        },
      );
      if (!response.ok) throw new Error(`网易云口味同步失败（${response.status}）`);
      const result = (await response.json()) as {
        liked_tracks: number;
        history_tracks: number;
        known_tracks: number;
      };
      setSyncMessage(
        `已同步 ${result.liked_tracks} 首喜欢和 ${result.history_tracks} 首播放记录；已知曲目 ${result.known_tracks} 首。`,
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "网易云口味同步失败");
    } finally {
      setIsSyncingTaste(false);
    }
  }

  function selectQueuedTrack(index: number) {
    audioRef.current?.pause();
    setQueue((previous) => {
      const selected = previous[index];
      if (!selected) return previous;
      return [selected, ...previous.filter((_, itemIndex) => itemIndex !== index)];
    });
    setElapsed(0);
    setIsPlaying(false);
  }

  async function submitFeedback(kind: "like" | "skip" | "complete", keepPlaying = false) {
    if (!sessionId || !current || isUpdating) return;
    const feedbackTrack = current;
    setIsUpdating(true);
    setError(null);
    if (kind !== "like") audioRef.current?.pause();
    try {
      const feedbackKey = `${sessionId}:${feedbackTrack.track.track_id}:${kind}`;
      if (pendingFeedback.current?.key !== feedbackKey) {
        pendingFeedback.current = { key: feedbackKey, eventId: crypto.randomUUID() };
      }
      const response = await fetch(`${apiBase()}/v1/sessions/${sessionId}/feedback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          event_id: pendingFeedback.current.eventId,
          track_id: feedbackTrack.track.track_id,
          kind,
          listened_seconds: elapsed,
          length: kind === "like" ? 7 : 8,
        }),
      });
      if (!response.ok) throw new Error(`反馈失败（${response.status}）`);
      const result = (await response.json()) as RadioResponse;
      pendingFeedback.current = null;
      setIntent(result.intent);
      if (kind === "like") {
        setLikedTrackIds((previous) => new Set(previous).add(feedbackTrack.track.track_id));
        setQueue((previous) => {
          if (previous[0]?.track.track_id !== feedbackTrack.track.track_id) return previous;
          const rerankedTail = result.queue.filter(
            (item) => item.track.track_id !== feedbackTrack.track.track_id,
          );
          return [feedbackTrack, ...rerankedTail];
        });
      } else {
        programTrackPosition.current += 1;
        const transition = transitionSpeechRef.current.get(programTrackPosition.current) ?? null;
        installQueue(result.queue, keepPlaying && transition === null);
        if (keepPlaying && transition) void playDjSpeech(transition);
      }
    } catch (reason) {
      resumeAfterFeedback.current = false;
      setError(reason instanceof Error ? reason.message : "反馈提交失败");
    } finally {
      setIsUpdating(false);
    }
  }

  async function togglePlayback() {
    const audio = audioRef.current;
    if (!audio || !current) return;
    if (isDjSpeaking) {
      stopDjSpeech();
    }
    if (audio.paused) {
      try {
        await audio.play();
        setIsPlaying(true);
      } catch {
        setError("浏览器没有开始播放，请再次点击播放按钮。");
      }
    } else {
      audio.pause();
      setIsPlaying(false);
    }
  }

  function seek(value: number) {
    if (!audioRef.current) return;
    audioRef.current.currentTime = value;
    setElapsed(value);
  }

  return (
    <main className="shell">
      <header className="topbar">
        <a className="brand" href="#top" aria-label="MuseRadio 首页">
          <span className="brand-mark">M</span>
          <span>MuseRadio</span>
        </a>
        <div className="status-pill" title={isConnected ? "API 已连接" : "等待 API 连接"}>
          <span className={`status-dot ${isConnected ? "connected" : ""}`} />
          {isConnected
            ? providerStatus?.netease.authenticated ? "NETEASE + MUSERADIO ONLINE" : "LOCAL RADIO ONLINE"
            : "API OFFLINE"}
        </div>
      </header>

      <section className="hero" id="top">
        <p className="eyebrow">AI MUSIC STATION · 7,989 TRACKS</p>
        <h1>说出此刻的心情，<br />让音乐自然发生。</h1>
        <p className="lede">从一句话开始，MuseRadio 理解场景、情绪与能量走势，并根据你的每次播放反馈调整接下来的声音。</p>
        <form className="prompt-card" onSubmit={requestRadio}>
          <label htmlFor="radio-prompt">你现在想听什么？</label>
          <textarea
            id="radio-prompt"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            disabled={isLoading}
          />
          <div className="prompt-actions">
            <div className="quick-tags" aria-label="快捷音乐需求">
              {quickPrompts.map((prompt) => (
                <button key={prompt} type="button" onClick={() => setQuery(prompt)}>{prompt}</button>
              ))}
            </div>
            <button className="generate" type="submit" disabled={isLoading || !query.trim()}>
              {isLoading ? "正在理解并检索…" : "生成电台"}<span>↗</span>
            </button>
          </div>
        </form>
        <div className="provider-row" aria-label="音乐源状态">
          <div>
            <span className="provider-indicator local">LOCAL</span>
            <strong>FMA + CLAP</strong>
          </div>
          <div>
            <span className={`provider-indicator ${providerStatus?.netease.authenticated ? "online" : ""}`}>
              NETEASE
            </span>
            <strong>
              {providerStatus?.netease.authenticated
                ? "账号已连接"
                : providerStatus?.netease.configured ? "等待登录" : "尚未配置"}
            </strong>
          </div>
          {providerStatus?.netease.authenticated && (
            <button type="button" onClick={() => void syncNeteaseTaste()} disabled={isSyncingTaste}>
              {isSyncingTaste ? "正在同步口味…" : "同步喜欢与历史"}
            </button>
          )}
          {syncMessage && <small>{syncMessage}</small>}
        </div>
        {error && <p className="error-message" role="alert">{error}</p>}
        {intentTags.length > 0 && (
          <div className="intent-row" aria-label="已解析音乐意图">
            <span>意图</span>{intentTags.map((tag) => <em key={tag}>{tag}</em>)}
            <small>{Math.round((intent?.energy_start ?? 0) * 100)} → {Math.round((intent?.energy_end ?? 0) * 100)} 能量</small>
          </div>
        )}
        {plan && (
          <section className="dj-brief" aria-label="AI DJ 节目计划">
            <div>
              <p className="eyebrow">ON AIR · {plan.planner === "anthropic" ? "AI PLANNED" : "LOCAL PLAN"}</p>
              <blockquote>{plan.opening_script}</blockquote>
              <small>
                {context?.weather
                  ? `${context.weather.location} · ${context.weather.description} · ${context.weather.temperature_c}°C`
                  : context?.period ?? "当前时段"}
                {plan.segments[0] ? ` · ${plan.segments[0].title} ${plan.segments[0].duration_minutes} 分钟` : ""}
              </small>
            </div>
            <form className="live-instruction" onSubmit={updateInstruction}>
              <input
                value={instruction}
                onChange={(event) => setInstruction(event.target.value)}
                placeholder="实时告诉 DJ：接下来更轻松，或者多放陌生歌曲…"
                aria-label="实时节目指令"
              />
              <button type="submit" disabled={!sessionId || !instruction.trim() || isUpdating}>
                {isUpdating ? "调整中…" : "调整后续节目"}
              </button>
            </form>
          </section>
        )}
      </section>

      <section className={`player-grid ${current ? "has-radio" : ""}`} aria-label="音乐播放器">
        <article className="now-playing">
          <div
            className="cover-art"
            aria-hidden="true"
            style={{ "--hue": hueFor(current?.track.track_id ?? "museradio") } as CSSProperties}
          >
            <div className="orb orb-one" /><div className="orb orb-two" />
            <span>{current ? "LIVE\nSIGNAL" : "READY\nTO TUNE"}</span>
          </div>
          <div className="track-copy">
            <p className="eyebrow">{current ? "NOW PLAYING · 01" : "YOUR STATION"}</p>
            <h2>{current?.track.title ?? "等待你的第一条电台"}</h2>
            <p className="artist">
              {current
                ? `${current.track.artist} · ${current.track.genres.join(" / ") || "Independent"}`
                : "在上方描述此刻需要的声音，真实 CLAP 检索结果会出现在这里。"}
            </p>

            <audio
              ref={audioRef}
              src={audioUrl}
              preload="metadata"
              onLoadedMetadata={(event) => setDuration(event.currentTarget.duration)}
              onTimeUpdate={(event) => setElapsed(event.currentTarget.currentTime)}
              onPause={() => setIsPlaying(false)}
              onPlay={() => setIsPlaying(true)}
              onEnded={() => void submitFeedback("complete", true)}
              onError={() => setIsPlaying(false)}
            />
            <input
              className="progress"
              type="range"
              min="0"
              max={Math.max(duration, 1)}
              step="0.1"
              value={Math.min(elapsed, Math.max(duration, 1))}
              onChange={(event) => seek(Number(event.target.value))}
              disabled={!current}
              aria-label="播放进度"
              style={{ "--progress": `${duration ? (elapsed / duration) * 100 : 0}%` } as CSSProperties}
            />
            <div className="time-row"><span>{formatTime(elapsed)}</span><span>{formatTime(duration || current?.track.duration_seconds || 0)}</span></div>
            <div className="transport">
              <button className="ghost skip" type="button" aria-label="跳过并重排" disabled={!current || isUpdating} onClick={() => void submitFeedback("skip", true)}>×</button>
              <button
                className="play"
                type="button"
                aria-label={isDjSpeaking ? "跳过串词并播放" : isPlaying ? "暂停" : "播放"}
                disabled={!current}
                onClick={() => void togglePlayback()}
              >
                {isPlaying ? "Ⅱ" : "▶"}
              </button>
              <button
                className="ghost like"
                type="button"
                aria-label={current && likedTrackIds.has(current.track.track_id) ? "已喜欢" : "喜欢并重排后续歌曲"}
                disabled={!current || isUpdating || likedTrackIds.has(current.track.track_id)}
                onClick={() => void submitFeedback("like")}
              >
                {current && likedTrackIds.has(current.track.track_id) ? "♥" : "♡"}
              </button>
            </div>
            {current && (
              <p className="semantic-score">
                {isDjSpeaking
                  ? "AI DJ ON AIR · CLICK PLAY TO SKIP DJ"
                  : `semantic match ${Math.round(current.score_components.semantic * 100)}%`}
              </p>
            )}
          </div>
        </article>

        <aside className="queue-panel">
          <div className="section-heading">
            <div><p className="eyebrow">UP NEXT</p><h2>接下来</h2></div>
            <span>{queue.length} tracks</span>
          </div>
          <div className="queue-list">
            {queue.length > 1 ? queue.slice(1).map((item, index) => (
              <button
                className="queue-item"
                key={item.track.track_id}
                type="button"
                onClick={() => selectQueuedTrack(index + 1)}
                aria-label={`播放 ${item.track.title}`}
              >
                <span className="queue-index">{String(index + 2).padStart(2, "0")}</span>
                <div><strong>{item.track.title}</strong><small>{item.track.artist} · {item.track.genres[0] ?? "Independent"}</small></div>
                <time>{formatTime(item.track.duration_seconds)}</time>
              </button>
            )) : (
              <div className="empty-queue">
                <span>∿</span>
                <p>生成电台后，个性化序列会在这里展开。</p>
              </div>
            )}
          </div>
        </aside>
      </section>
    </main>
  );
}
