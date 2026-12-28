import { cn } from "../lib/utils";

export const POSITIONS = [
  { value: "bottom-right", label: "Bottom right" },
  { value: "bottom-left", label: "Bottom left" },
  { value: "top-right", label: "Top right" },
  { value: "top-left", label: "Top left" },
];

/** A small picture of a label with the box in the chosen corner. */
export default function StickerPreview({ position }) {
  const pos = {
    "bottom-right": "bottom-1.5 right-1.5",
    "bottom-left": "bottom-1.5 left-1.5",
    "top-right": "top-1.5 right-1.5",
    "top-left": "top-1.5 left-1.5",
  }[position];
  return (
    <div className="relative h-16 w-12 shrink-0 rounded-md border border-line bg-white">
      <div className="absolute left-1.5 right-1.5 top-5 h-3 rounded-sm bg-[repeating-linear-gradient(90deg,#1F2A1B_0_1px,transparent_1px_3px)] opacity-40" />
      <div className={cn("absolute h-3 w-5 rounded-[2px] border border-forest bg-white", pos)}>
        <div className="h-1 bg-forest" />
      </div>
    </div>
  );
}
