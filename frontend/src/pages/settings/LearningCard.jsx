import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Brain, Check, X, PencilSimple, ArrowsClockwise, Trash } from "@phosphor-icons/react";
import { getLearning, updateLearning, scanLearning, errorMessage } from "../../lib/api";
import { Textarea, Spinner } from "../../components/ui/primitives";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import SettingsCard from "./SettingsCard";

const TABS = [
  ["answers", "Suggested answers", "Answers your team gave customers. Approve one and the bot uses it from then on."],
  ["questions", "Open questions", "Questions the bot handed to your team. Write an answer and approve it so the bot can answer next time."],
  ["corrections", "Order corrections", "Details the bot saved that your team changed. Mark them seen; tell Claude if the same mistake keeps coming."],
  ["approved", "Approved", "What the bot uses now, besides your shop facts. Remove anything that's no longer true."],
];

/** One suggestion: question, answer (editable) and its buttons. */
function Item({ item, tab, onDone }) {
  const [editing, setEditing] = useState(tab === "questions");
  const [question, setQuestion] = useState(item.question);
  const [answer, setAnswer] = useState(item.answer);
  const [busy, setBusy] = useState(false);
  const act = async (patch, done) => {
    setBusy(true);
    try {
      await updateLearning(item.id, patch);
      toast.success(done);
      onDone();
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't save"));
      setBusy(false);
    }
  };
  const approve = () => act({ status: "approved", ...(editing ? { question, answer } : {}) }, "Approved: the bot uses it now");
  return (
    <li className="rounded-lg border border-line bg-white p-3" data-testid={`learning-${item.id}`}>
      {editing && tab !== "corrections" ? (
        <div className="space-y-2">
          <Textarea rows={2} value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={600} aria-label="Question" />
          <Textarea rows={3} value={answer} onChange={(e) => setAnswer(e.target.value)} maxLength={1200} aria-label="Answer"
            placeholder="The answer the bot should give" />
        </div>
      ) : (
        <>
          <p className="text-sm font-medium text-ink">{item.question}</p>
          {item.answer && <p className="mt-1 whitespace-pre-wrap text-sm text-muted">{item.answer}</p>}
        </>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <span className="mr-auto text-xs text-muted">
          {item.example || (item.times > 1 ? `Seen ${item.times} times` : "Seen once")}
        </span>
        {tab === "corrections" ? (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => act({ status: "done" }, "Marked as seen")}>
            <Check size={14} /> Seen
          </Button>
        ) : tab === "approved" ? (
          <>
            {editing ? (
              <Button size="sm" disabled={busy || !answer.trim()} onClick={() => act({ question, answer }, "Saved")}>
                <Check size={14} /> Save
              </Button>
            ) : (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => setEditing(true)}>
                <PencilSimple size={14} /> Edit
              </Button>
            )}
            <Button size="sm" variant="outline" disabled={busy} onClick={() => act({ status: "ignored" }, "Removed: the bot no longer uses it")}>
              <Trash size={14} /> Remove
            </Button>
          </>
        ) : (
          <>
            {!editing && (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => setEditing(true)}>
                <PencilSimple size={14} /> Edit
              </Button>
            )}
            <Button size="sm" variant="outline" disabled={busy} onClick={() => act({ status: "ignored" }, "Ignored")}>
              <X size={14} /> Ignore
            </Button>
            <Button size="sm" disabled={busy || !(editing ? answer : item.answer).trim()} onClick={approve} data-testid="learning-approve">
              <Check size={14} /> Approve
            </Button>
          </>
        )}
      </div>
    </li>
  );
}

/** Settings card: what the bot could learn from chats. Nothing reaches the bot until the owner approves it. */
export default function LearningCard() {
  const [data, setData] = useState(null);
  const [tab, setTab] = useState("answers");
  const [scanning, setScanning] = useState(false);
  const load = useCallback(() => getLearning().then(setData).catch(() => setData({ answers: [], questions: [], corrections: [], approved: [] })), []);
  useEffect(() => {
    load();
  }, [load]);

  const scan = async () => {
    setScanning(true);
    try {
      const r = await scanLearning(7);
      toast.success(r.replies_read ? `Read ${r.replies_read} messages: ${r.answers} answers and ${r.questions} questions suggested` : "Nothing new to learn from the last 7 days");
      load();
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't look through the chats"));
    } finally {
      setScanning(false);
    }
  };

  const [, , help] = TABS.find(([k]) => k === tab);
  const items = data?.[tab] || [];
  return (
    <SettingsCard
      title="Learned from chats"
      description="Every night the app reads the day's chats and suggests what the bot could learn. Nothing is used until you approve it."
      testId="learning-card"
      footer={
        <Button variant="outline" onClick={scan} disabled={scanning} data-testid="learning-scan">
          {scanning ? <Spinner /> : <ArrowsClockwise size={16} />} Look through the last 7 days now
        </Button>
      }
    >
      <div className="flex flex-wrap gap-1.5" role="tablist">
        {TABS.map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={cn("rounded-full border px-3 py-1 text-[13px] font-medium transition-colors",
              tab === key ? "border-forest bg-forest text-white" : "border-line bg-white text-muted hover:bg-forest-50")}
          >
            {label} {data && `(${(data[key] || []).length})`}
          </button>
        ))}
      </div>
      <p className="mt-3 text-sm text-muted">{help}</p>
      {!data ? (
        <div className="flex justify-center py-6 text-muted"><Spinner /></div>
      ) : items.length === 0 ? (
        <p className="mt-4 flex items-center gap-2 rounded-lg bg-sand/60 p-4 text-sm text-muted">
          <Brain size={18} /> Nothing here yet.
        </p>
      ) : (
        <ul className="mt-3 space-y-2">
          {items.map((item) => (
            <Item key={`${item.id}|${item.status}`} item={item} tab={tab} onDone={load} />
          ))}
        </ul>
      )}
    </SettingsCard>
  );
}
