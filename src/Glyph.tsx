import type { CSSProperties, ReactNode } from "react";

const LIGHT = "#f2f4f7";
const DARK = "#23272e";
const EDGE = "#59616d";
const font: CSSProperties = { fontFamily: '"Motiva Sans", Arial, sans-serif', fontWeight: 700 };

const Letter = ({ children, x = 24, y = 24, size = 22, fill = LIGHT }: {
  children: ReactNode; x?: number; y?: number; size?: number; fill?: string;
}) => (
  <text x={x} y={y} fontSize={size} fill={fill} style={font} textAnchor="middle"
    dominantBaseline="central">{children}</text>
);

function shape(control: string, vec: [number, number]): ReactNode {
  switch (control) {
    case "A": case "B": case "X": case "Y":
      return (<>
        <circle cx="24" cy="25.5" r="20" fill="#0d0f12" />
        <circle cx="24" cy="23.5" r="20" fill={DARK} stroke={EDGE} strokeWidth="1.5" />
        <path d="M9 17a17 17 0 0 1 30 0" fill="none" stroke="#fff" strokeOpacity=".16" strokeWidth="2" />
        <Letter>{control}</Letter>
      </>);
    case "UP": case "DOWN": case "LEFT": case "RIGHT": {
      const angle = { UP: 0, RIGHT: 90, DOWN: 180, LEFT: 270 }[control];
      return (<>
        <path d="M17 6q0-2 2-2h10q2 0 2 2v11h11q2 0 2 2v10q0 2-2 2H31v11q0 2-2 2H19q-2 0-2-2V31H6q-2 0-2-2V19q0-2 2-2h11z"
          fill={DARK} stroke={EDGE} strokeWidth="1.5" />
        <g transform={`rotate(${angle} 24 24)`}>
          <path d="M18.5 7q0-1.5 1.5-1.5h8q1.5 0 1.5 1.5v11L24 22l-5.500-4z" fill={LIGHT} />
          <path d="M24 9l3.500 5h-7z" fill={DARK} />
        </g>
      </>);
    }
    case "L1": case "R1":
      return (<>
        <path transform={control === "R1" ? "translate(48 0) scale(-1 1)" : undefined}
          d="M4 34V24Q4 12 18 12H40q4 0 4 4V34q0 2-2 2H6q-2 0-2-2z"
          fill={DARK} stroke={EDGE} strokeWidth="1.5" />
        <Letter y={25} size={18}>{control}</Letter>
      </>);
    case "L2": case "R2":
      return (<>
        <path transform={control === "R2" ? "translate(48 0) scale(-1 1)" : undefined}
          d="M8 40Q5 22 13 10 17 4 26 4h9q5 0 5 5V38q0 4-4 4H11q-2.500 0-3-2z"
          fill={DARK} stroke={EDGE} strokeWidth="1.5" />
        <Letter y={26} size={18}>{control}</Letter>
      </>);
    case "L3": case "R3":
      return (<>
        <circle cx="24" cy="24" r="20" fill="#14171b" stroke={EDGE} strokeWidth="1.5" />
        <circle cx="24" cy="24" r="14" fill={LIGHT} />
        <Letter size={14} fill={DARK}>{control}</Letter>
      </>);
    case "LS": case "RS": {
      const [x, y] = vec;
      const len = Math.hypot(x, y);
      const angle = (Math.atan2(y, x) * 180) / Math.PI;
      return (<>
        <circle cx="24" cy="24" r="21" fill="#14171b" stroke={EDGE} strokeWidth="1.5" />
        {len > 0.1 && (
          <path transform={`rotate(${angle} 24 24)`} d="M44 24l-6-6v12z" fill="#3ddc97" />
        )}
        <circle cx={24 + x * 4} cy={24 + y * 4} r="9" fill={DARK} stroke={LIGHT} strokeWidth="2" />
        <Letter x={24 + x * 4} y={24 + y * 4} size={11}>{control === "LS" ? "L" : "R"}</Letter>
      </>);
    }
    case "VIEW":
      return (<>
        <rect x="3" y="11" width="42" height="26" rx="13" fill={DARK} stroke={EDGE} strokeWidth="1.5" />
        <rect x="16" y="17" width="11" height="9" rx="1.5" fill="none" stroke={LIGHT} strokeWidth="2" />
        <rect x="21" y="22" width="11" height="9" rx="1.5" fill={DARK} stroke={LIGHT} strokeWidth="2" />
      </>);
    case "MENU":
      return (<>
        <rect x="3" y="11" width="42" height="26" rx="13" fill={DARK} stroke={EDGE} strokeWidth="1.5" />
        <path d="M16 19h16M16 24h16M16 29h16" stroke={LIGHT} strokeWidth="2.500" strokeLinecap="round" />
      </>);
    case "L4": case "L5": case "R4": case "R5":
      return (<>
        <rect x="8" y="5" width="32" height="38" rx="9" fill={DARK} stroke={EDGE} strokeWidth="1.5" />
        <Letter size={18}>{control}</Letter>
      </>);
    default:
      return (<>
        <rect x="4" y="8" width="40" height="32" rx="8" fill={DARK} stroke={EDGE} strokeWidth="1.5" />
        <Letter size={11}>{control.replace("KEY", "#")}</Letter>
      </>);
  }
}

export function Glyph({ control, vec = [0, 0], size = 40 }: {
  control: string; vec?: [number, number]; size?: number;
}) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" style={{ flexShrink: 0, display: "block" }}>
      {shape(control, vec)}
    </svg>
  );
}

export const Combo = ({ value, size = 28 }: { value: string; size?: number }) => (
  <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
    {value.split("+").map((c, i) => (
      <span key={c} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
        {i > 0 && "+"}<Glyph control={c} size={size} />
      </span>
    ))}
  </span>
);
