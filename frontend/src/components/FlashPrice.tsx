import { useEffect, useRef, useState } from "react";
import { formatPrice } from "@/lib/format";

const HOLD = 80; // Milliseconds before the highlight starts to fade

/** A price that lights up green or red when it changes. Give each ticker its own key. */
export function FlashPrice({ price, className = "" }: { price: number; className?: string }) {
  const [flash, setFlash] = useState("");
  const last = useRef(price);

  useEffect(() => {
    if (price === last.current) return;
    setFlash(price > last.current ? "flash-up" : "flash-down");
    last.current = price;
    const timer = setTimeout(() => setFlash(""), HOLD);
    return () => clearTimeout(timer);
  }, [price]);

  return (
    <span className={`figures flash rounded-xs px-1 ${flash} ${className}`}>
      {formatPrice(price)}
    </span>
  );
}
