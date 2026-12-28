import { useLayoutEffect, useRef, useState } from "react";

/**
 * Tính scroll.y cho body của AntD Table dựa trên CHIỀU CAO THẬT của ô chứa bảng
 * (do flexbox cấp) → bảng luôn vừa khít, thanh cuộn nằm TRONG bảng, không sinh
 * scroll toàn trang/layout.
 *
 * Cách dùng: ô chứa bảng phải là flex item co giãn (flex:1; min-height:0) để
 * `clientHeight` phản ánh đúng không gian còn lại. Hook đo chính ô đó nên không
 * phụ thuộc vị trí cuộn hay window.innerHeight (ổn định hơn cách đo cũ).
 *
 * @param {number} reserve - px chừa cho header-cột + phân trang + thanh cuộn ngang
 *   + padding-bottom của ô chứa (mặc định 96). y = clientHeight - reserve.
 * @returns {[React.RefObject, number]} ref gắn vào ô chứa Table, và giá trị scroll.y.
 */
export function useTableScrollY(reserve = 96) {
  const ref = useRef(null);
  const [y, setY] = useState(240);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const calc = () => {
      const h = el.clientHeight;
      if (h > 0) setY(Math.max(120, Math.floor(h - reserve)));
    };
    calc();
    const ro = new ResizeObserver(calc);
    ro.observe(el);
    window.addEventListener("resize", calc);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", calc);
    };
  }, [reserve]);

  return [ref, y];
}
