// Render's free plan puts the API to sleep; waking it takes up to a minute. During that time a request
// either hangs or fails without a response. Keep trying, and tell the caller when it's worth saying so.
const RETRY_EVERY_MS = 3000;
const SAY_SO_AFTER_MS = 4000;
const GIVE_UP_AFTER_MS = 2 * 60 * 1000;

// Runs request() until the server answers. An answer with an error status (wrong password, ...) is thrown
// straight away. onWaiting(true) when it's taking long, onWaiting(false) once it's over.
export async function withWakeUp(request, onWaiting = () => {}) {
  const started = Date.now();
  const timer = setTimeout(() => onWaiting(true), SAY_SO_AFTER_MS);
  try {
    for (;;) {
      try {
        return await request();
      } catch (err) {
        if (err?.response || Date.now() - started > GIVE_UP_AFTER_MS) throw err;
        onWaiting(true);
        await new Promise((resolve) => setTimeout(resolve, RETRY_EVERY_MS));
      }
    }
  } finally {
    clearTimeout(timer);
    onWaiting(false);
  }
}
