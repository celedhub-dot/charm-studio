import { useEffect, useRef, useState } from "react";
import { ImageSquare } from "@phosphor-icons/react";
import { getProductPhoto } from "../lib/api";

// Photos are fetched with the login token, so they're turned into blob: URLs and kept for the session.
const urls = new Map(); // file name -> Promise<object URL>
function load(file) {
  if (!urls.has(file)) {
    urls.set(file, getProductPhoto(file).then((blob) => URL.createObjectURL(blob)).catch((e) => { urls.delete(file); throw e; }));
  }
  return urls.get(file);
}

/** The photo that the Business OS has for an SKU. It is loaded when it comes near the screen; a click opens it large. */
export default function ProductPhoto({ file, sku }) {
  const [url, setUrl] = useState("");
  const box = useRef(null);
  useEffect(() => {
    setUrl("");
    if (!file) return undefined;
    let on = true;
    const seen = new IntersectionObserver((entries) => {
      if (!entries.some((e) => e.isIntersecting)) return;
      seen.disconnect();
      load(file).then((u) => on && setUrl(u)).catch(() => {});
    }, { rootMargin: "300px" });
    seen.observe(box.current);
    return () => { on = false; seen.disconnect(); };
  }, [file]);
  return (
    <div ref={box} className="grid h-16 w-16 place-items-center overflow-hidden rounded-lg border border-line bg-cream" title={file ? undefined : "The Business OS has no photo of this SKU"}>
      {url ? (
        <a href={url} target="_blank" rel="noreferrer" aria-label={`Open the photo of ${sku}`}>
          <img src={url} alt={sku} className="h-16 w-16 object-cover" data-testid="sku-photo" />
        </a>
      ) : (
        <ImageSquare size={22} className="text-muted" aria-hidden="true" />
      )}
    </div>
  );
}
