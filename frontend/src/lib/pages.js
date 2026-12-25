// Loads a page's file. After an update the old files are gone from the site: an open tab then reloads itself once to get
// the new version, instead of showing an empty page.
const RELOADED = "reloaded-for-update";

export const pageLoader = (load) => async (quiet = false) => {
  try {
    const page = await load();
    if (quiet !== true) sessionStorage.removeItem(RELOADED);
    return page;
  } catch (err) {
    if (quiet === true) return null; // fetched ahead of time: tried again when the page is opened
    if (sessionStorage.getItem(RELOADED)) throw err;
    sessionStorage.setItem(RELOADED, "1");
    window.location.reload();
    return new Promise(() => {}); // the page is reloading
  }
};
