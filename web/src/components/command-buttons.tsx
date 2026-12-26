"use client";

import { useState, useTransition } from "react";
import { enqueueEpisodeCommand } from "@/app/actions";

type Props = {
  channelSlug: string;
  episodeSlug: string;
  episodeId: string;
};

type AllowedCmd = "plan_scenes" | "produce_smoke" | "produce_master";

const BUTTONS: { cmd: AllowedCmd; label: string; style: string }[] = [
  {
    cmd: "plan_scenes",
    label: "Plan",
    style: "border-cyan-500/40 bg-cyan-500/10 text-cyan-200 hover:bg-cyan-500/20",
  },
  {
    cmd: "produce_smoke",
    label: "Smoke",
    style: "border-amber-500/40 bg-amber-500/10 text-amber-200 hover:bg-amber-500/20",
  },
  {
    cmd: "produce_master",
    label: "Master",
    style: "border-emerald-500/40 bg-emerald-500/10 text-emerald-200 hover:bg-emerald-500/20",
  },
];

export function CommandButtons({ channelSlug, episodeSlug, episodeId }: Props) {
  const [isPending, startTransition] = useTransition();
  const [activeCmd, setActiveCmd] = useState<AllowedCmd | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  function trigger(cmd: AllowedCmd) {
    setActiveCmd(cmd);
    setFeedback(null);
    startTransition(async () => {
      const res = await enqueueEpisodeCommand({ channelSlug, episodeSlug, episodeId, command: cmd });
      setActiveCmd(null);
      if (res.ok) {
        setFeedback(`Queued #${res.id}`);
      } else {
        setFeedback(res.error);
      }
    });
  }

  return (
    <div className="flex flex-col items-start gap-1">
      <div className="flex flex-wrap gap-1.5">
        {BUTTONS.map(({ cmd, label, style }) => (
          <button
            key={cmd}
            type="button"
            disabled={isPending}
            onClick={() => trigger(cmd)}
            className={`cursor-pointer rounded border px-2 py-0.5 text-[11px] font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${style}`}
          >
            {isPending && activeCmd === cmd ? "..." : label}
          </button>
        ))}
      </div>
      {feedback && <span className="font-mono text-[10px] text-slate-400">{feedback}</span>}
    </div>
  );
}
