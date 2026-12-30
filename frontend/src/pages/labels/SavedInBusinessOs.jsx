import { useEffect, useState } from "react";
import { getSavedLabels } from "../../lib/api";

/** Whether these labels are saved in the Business OS. It never holds up the work here. */
export default function SavedInBusinessOs({ id }) {
  const [state, setState] = useState(null);
  useEffect(() => {
    let on = true, timer, tries = 0;
    const look = () => getSavedLabels(id).then((s) => { if (on) setState(s); return s.done; }).catch(() => false)
      .then((done) => { if (on && !done && ++tries < 40) timer = setTimeout(look, tries < 15 ? 2000 : 10000); });
    look();
    return () => { on = false; clearTimeout(timer); };
  }, [id]);
  const text = !state || (!state.done && !state.waiting) ? "Saving in the Business OS…"
    : state.refused ? "Not saved in the Business OS yet: it no longer accepts this connection. Open Labels in the Business OS and connect Label Studio again. These labels are kept and then sent by themselves."
    : !state.done ? "The Business OS doesn't answer. These labels are kept and sent by themselves later."
      : `Business OS: ${state.saved} saved${state.twice ? `, ${state.twice} already saved before` : ""}`;
  return <p className="text-sm text-muted" role="status" data-testid="saved-in-business-os">{text}</p>;
}
