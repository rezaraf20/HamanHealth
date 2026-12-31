import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

export type NoteRange = { label: string; range: () => { from: string; to: string } };

const QUICK = ["Same as usual", "Bothered me a lot", "Woke me up"];
const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

/** The user's own notes between `from` and `to`, and a box to add one for one of `ranges`. */
export function CoughNotes({ from, to, ranges }: { from: string; to: string; ranges: NoteRange[] }) {
  const qc = useQueryClient();
  const notes = useQuery({ queryKey: ["notes", from, to], queryFn: () => api.notes.list(from, to) });
  const [text, setText] = useState("");
  const [picked, setPicked] = useState(0);
  const refresh = () => qc.invalidateQueries({ queryKey: ["notes"] });

  const add = useMutation({
    mutationFn: () => {
      const r = (ranges[picked] ?? ranges[0]!).range();
      return api.notes.add(r.from, r.to, text.trim());
    },
    onSuccess: () => {
      setText("");
      void refresh();
      toast.success("Note saved");
    },
    // The text stays in the box, so nothing typed at night is lost.
    onError: () => toast.error("Could not save the note. Your text is still here."),
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.notes.remove(id),
    onSuccess: refresh,
    onError: () => toast.error("Could not delete the note."),
  });

  const chip = "rounded-full border px-3 py-1.5 text-xs";

  return (
    <section className="card-soft w-full space-y-3 p-4 text-left">
      <p className="text-sm font-semibold">My notes</p>
      <div className="flex flex-wrap gap-2">
        {ranges.map((r, i) => (
          <button key={r.label} type="button" onClick={() => setPicked(i)} aria-pressed={picked === i}
            className={cn(chip, picked === i && "border-primary bg-primary text-primary-foreground")}>
            {r.label}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        {QUICK.map((q) => (
          <button key={q} type="button" className={chip} onClick={() => setText((v) => (v ? `${v}. ${q}` : q))}>
            + {q}
          </button>
        ))}
      </div>
      <textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} rows={3}
        placeholder="Anything your doctor should know" aria-label="Note"
        className="w-full rounded-2xl border bg-background px-4 py-3 text-base outline-none focus:border-primary" />
      <button type="button" onClick={() => add.mutate()} disabled={!text.trim() || add.isPending}
        className="h-11 w-full rounded-full bg-primary text-sm font-semibold text-primary-foreground disabled:opacity-50">
        {add.isPending ? "Saving…" : "Save note"}
      </button>
      {!!notes.data?.length && (
        <ul className="divide-y">
          {notes.data.map((n) => (
            <li key={n.id} className="flex items-start gap-3 py-3">
              <div className="min-w-0 flex-1">
                <p className="text-xs text-muted-foreground tabular-nums">
                  {clock(n.from_at)}
                  {clock(n.to_at) !== clock(n.from_at) && ` – ${clock(n.to_at)}`}
                </p>
                <p className="text-sm break-words whitespace-pre-wrap">{n.text}</p>
              </div>
              <button type="button" onClick={() => remove.mutate(n.id)} aria-label="Delete note" className="grid size-10 shrink-0 place-items-center">
                <Trash2 className="size-4 text-muted-foreground" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
