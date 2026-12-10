import React, { useEffect, useRef, useState } from "react";
import Hls from "hls.js";
import { savePlaybackProgress } from "../api";
import type { PlaybackPayload } from "../types";

interface Props {
  playback: PlaybackPayload;
  onClose?: () => void;
}

interface QualityLevel {
  index: number;
  label: string;
}

export const VideoPlayer: React.FC<Props> = ({ playback, onClose }) => {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const hlsRef = useRef<Hls | null>(null);

  const [levels, setLevels] = useState<QualityLevel[]>([]);
  const [selectedLevel, setSelectedLevel] = useState<number>(-1); // -1 = Auto
  const [playbackRate, setPlaybackRate] = useState<number>(1);
  const [selectedSubtitle, setSelectedSubtitle] = useState<string>(
    playback.subtitles.length > 0 ? playback.subtitles[0].language : "off"
  );
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;

    setLoading(true);
    setError(null);

    if (Hls.isSupported()) {
      const hls = new Hls({
        xhrSetup: (xhr) => {
          xhr.withCredentials = true;
        },
      });
      hlsRef.current = hls;
      hls.loadSource(playback.master_playlist_url);
      hls.attachMedia(video);

      hls.on(Hls.Events.MANIFEST_PARSED, (_ev, data) => {
        setLoading(false);
        const parsedLevels = data.levels.map((lvl, idx) => ({
          index: idx,
          label: lvl.height ? `${lvl.height}p` : `Level ${idx}`,
        }));
        setLevels(parsedLevels);
        if (playback.resume_position_sec > 0) {
          video.currentTime = playback.resume_position_sec;
        }
      });

      hls.on(Hls.Events.ERROR, (_ev, data) => {
        if (data.fatal) {
          setLoading(false);
          setError(`Playback error: ${data.type} (${data.details})`);
        }
      });

      return () => {
        hls.destroy();
        hlsRef.current = null;
      };
    } else if (video.canPlayType("application/vnd.apple.mpegurl")) {
      video.src = playback.master_playlist_url;
      setLoading(false);
    } else {
      setLoading(false);
      setError("HLS playback is not supported in this browser.");
    }
  }, [playback.master_playlist_url, playback.resume_position_sec]);

  // Synchronize selected subtitle track
  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    const tracks = video.textTracks;
    for (let i = 0; i < tracks.length; i++) {
      tracks[i].mode = tracks[i].language === selectedSubtitle ? "showing" : "disabled";
    }
  }, [selectedSubtitle, playback.subtitles]);

  const handleQualityChange = (idx: number) => {
    setSelectedLevel(idx);
    if (hlsRef.current) {
      hlsRef.current.currentLevel = idx;
    }
  };

  const handleSpeedChange = (rate: number) => {
    setPlaybackRate(rate);
    if (videoRef.current) {
      videoRef.current.playbackRate = rate;
    }
  };

  const handleTimeUpdate = () => {
    const video = videoRef.current;
    if (!video) return;
    if (Math.floor(video.currentTime) % 5 === 0) {
      savePlaybackProgress(playback.video_id, video.currentTime, video.ended);
    }
  };

  return (
    <div className="player-card">
      <div className="player-header">
        <h3>{playback.title}</h3>
        {onClose && (
          <button className="btn-secondary" onClick={onClose}>
            Close Player
          </button>
        )}
      </div>

      {loading && <div className="player-status">Loading HLS stream...</div>}
      {error && <div className="error-banner">{error}</div>}

      <video
        ref={videoRef}
        controls
        playsInline
        crossOrigin="use-credentials"
        poster={playback.thumbnail_url || undefined}
        onTimeUpdate={handleTimeUpdate}
        onEnded={() => {
          if (videoRef.current) {
            savePlaybackProgress(playback.video_id, videoRef.current.currentTime, true);
          }
        }}
        className="video-element"
      >
        {playback.subtitles.map((sub) =>
          sub.url ? (
            <track
              key={sub.id}
              kind="subtitles"
              src={sub.url}
              srcLang={sub.language}
              label={sub.language}
              default={sub.language === selectedSubtitle}
            />
          ) : null
        )}
      </video>

      <div className="player-controls-bar">
        <label>
          Quality:
          <select value={selectedLevel} onChange={(e) => handleQualityChange(Number(e.target.value))}>
            <option value={-1}>Auto (ABR)</option>
            {levels.map((lvl) => (
              <option key={lvl.index} value={lvl.index}>
                {lvl.label}
              </option>
            ))}
          </select>
        </label>

        <label>
          Speed:
          <select value={playbackRate} onChange={(e) => handleSpeedChange(Number(e.target.value))}>
            {[0.5, 1, 1.25, 1.5, 2].map((r) => (
              <option key={r} value={r}>
                {r}x
              </option>
            ))}
          </select>
        </label>

        <label>
          Subtitles:
          <select value={selectedSubtitle} onChange={(e) => setSelectedSubtitle(e.target.value)}>
            <option value="off">Off</option>
            {playback.subtitles.map((sub) => (
              <option key={sub.id} value={sub.language}>
                {sub.language} (.vtt)
              </option>
            ))}
          </select>
        </label>
      </div>
    </div>
  );
};
