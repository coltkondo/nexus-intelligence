import { Pause, Play, Radio, SkipBack, SkipForward } from "lucide-react";
import { speeds, useStorm } from "./store";
import {
  formatDayUtc,
  formatUtc,
  frameGaps,
  type StormFrame,
} from "./timeline";

function percent(frames: StormFrame[], time: string): number {
  if (frames.length < 2) return 0;
  const start = Date.parse(frames[0].frame_time);
  const end = Date.parse(frames.at(-1)!.frame_time);
  if (end <= start) return 0;
  return Math.min(
    100,
    Math.max(0, ((Date.parse(time) - start) / (end - start)) * 100),
  );
}

export default function StormTimeline() {
  const frames = useStorm((state) => state.frames);
  const index = useStorm((state) => state.frameIndex);
  const playing = useStorm((state) => state.playing);
  const loop = useStorm((state) => state.loop);
  const speed = useStorm((state) => state.speed);
  const pendingFrame = useStorm((state) => state.pendingFrame);
  const selected = frames[index];
  const gaps = frameGaps(frames);
  const store = useStorm.getState;

  return (
    <div className="storm-timeline">
      <div className="storm-timeline-controls">
        <button
          type="button"
          className="icon-button storm-play"
          aria-label={
            playing ? "Pause radar animation" : "Play radar animation"
          }
          title={playing ? "Pause" : "Play"}
          disabled={!frames.length}
          onClick={() => (playing ? store().pause() : store().play())}
        >
          {playing ? <Pause size={16} /> : <Play size={16} />}
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label="Previous radar frame"
          title="Previous frame"
          disabled={!frames.length}
          onClick={() => store().step(-1)}
        >
          <SkipBack size={15} />
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label="Next radar frame"
          title="Next frame"
          disabled={!frames.length}
          onClick={() => store().step(1)}
        >
          <SkipForward size={15} />
        </button>
        <button
          type="button"
          className="tool-button"
          aria-label="Return to latest frame"
          aria-pressed={index === frames.length - 1 && frames.length > 0}
          disabled={!frames.length}
          onClick={() => store().goLive()}
        >
          <Radio size={14} />
          Live
        </button>
        <label className="storm-speed">
          <span>Speed</span>
          <select
            aria-label="Playback speed"
            value={speed}
            onChange={(event) =>
              store().set({ speed: Number(event.target.value) })
            }
          >
            {speeds.map((value) => (
              <option key={value} value={value}>
                {value}×
              </option>
            ))}
          </select>
        </label>
        <label className="storm-loop">
          <input
            type="checkbox"
            checked={loop}
            aria-label="Loop playback"
            onChange={(event) => store().set({ loop: event.target.checked })}
          />
          Loop
        </label>
        <div className="storm-frame-readout" aria-live="polite">
          <strong>{selected ? formatUtc(selected.frame_time) : "—"}</strong>
          {selected && (
            <span>
              {formatDayUtc(selected.frame_time)} · frame{" "}
              {frames.length ? index + 1 : 0}/{frames.length}
            </span>
          )}
          {pendingFrame && (
            <span className="storm-pending">
              loading {formatUtc(pendingFrame)}
            </span>
          )}
        </div>
      </div>

      <div className="storm-scrub">
        <input
          type="range"
          min={0}
          max={Math.max(0, frames.length - 1)}
          step={1}
          value={frames.length ? Math.min(index, frames.length - 1) : 0}
          disabled={frames.length < 2}
          aria-label="Radar frame"
          aria-valuetext={
            selected
              ? `${formatUtc(selected.frame_time)}, frame ${index + 1} of ${frames.length}`
              : "No frames"
          }
          onChange={(event) => store().selectFrame(Number(event.target.value))}
        />
        <div className="storm-ticks" aria-hidden="true">
          {frames.map((frame, position) => (
            <span
              key={frame.frame_time}
              className={position === index ? "active" : ""}
              style={{ left: `${percent(frames, frame.frame_time)}%` }}
            />
          ))}
          {gaps.map((gap) => (
            <span
              key={`gap-${gap.to}`}
              className="storm-gap"
              style={{ left: `${percent(frames, gap.to)}%` }}
              title={`Missing frames between ${formatUtc(gap.from)} and ${formatUtc(gap.to)}`}
            />
          ))}
        </div>
        <div className="storm-range" aria-hidden="true">
          <span>{frames.length ? formatUtc(frames[0].frame_time) : "—"}</span>
          <span>
            {gaps.length
              ? `${gaps.length} gap${gaps.length === 1 ? "" : "s"} · no interpolated frames`
              : "Provider timestamps only"}
          </span>
          <span>
            {frames.length ? formatUtc(frames.at(-1)!.frame_time) : "—"}
          </span>
        </div>
      </div>
    </div>
  );
}
