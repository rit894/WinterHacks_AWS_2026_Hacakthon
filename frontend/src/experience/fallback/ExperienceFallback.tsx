/**
 * Static 2D Miniature Winter Valley illustration used automatically when:
 * - WebGL is unsupported or context is lost
 * - prefers-reduced-motion: reduce is active
 * - The user explicitly toggles Low-Power / 2D Mode
 */

export function ExperienceFallback({
  progress,
  reason,
}: {
  progress: number;
  reason?: string;
}) {
  // Smoothly interpolate visual warmth from frost blue (0) to warm amber (1) across scenes 6-7
  const warmth = Math.min(1, Math.max(0, (progress - 0.62) / 0.28));
  const showNetwork = progress >= 0.56 && progress <= 0.92;
  const vanT = Math.min(1, Math.max(0, (progress - 0.25) / 0.55));
  const vanX = 180 + vanT * 600;
  const vanY = 470 - Math.sin(vanT * Math.PI) * 58;

  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        position: "relative",
        overflow: "hidden",
        background:
          "linear-gradient(180deg, #07111F 0%, #0D2036 48%, #142C46 100%)",
      }}
    >
      <svg
        viewBox="0 0 1200 700"
        preserveAspectRatio="xMidYMid slice"
        role="img"
        aria-label="WarmRoute miniature winter valley illustration showing snowy mountains, collection depot, winding valley road, relief vehicle, and shelters warming from frost to amber."
        style={{ width: "100%", height: "100%", display: "block" }}
      >
        <defs>
          <linearGradient id="wr-sky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#07111F" />
            <stop offset="65%" stopColor="#10243C" />
            <stop offset="100%" stopColor={warmth > 0.5 ? "#263344" : "#142C46"} />
          </linearGradient>
          <radialGradient id="wr-warm-glow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#FFAD55" stopOpacity={0.35 * warmth + 0.08} />
            <stop offset="100%" stopColor="#FFAD55" stopOpacity="0" />
          </radialGradient>
        </defs>

        <rect width="1200" height="700" fill="url(#wr-sky)" />

        {/* Distant alpine silhouettes */}
        <polygon points="0,470 190,190 410,470" fill="#11263E" />
        <polygon points="190,190 130,280 205,260 250,285" fill="#DCE8F4" opacity="0.88" />
        <polygon points="280,470 540,150 820,470" fill="#17324F" />
        <polygon points="540,150 475,245 555,228 615,255" fill="#E6F0FA" opacity="0.9" />
        <polygon points="690,470 960,200 1200,470" fill="#122840" />
        <polygon points="960,200 905,280 970,268 1020,290" fill="#DCE8F4" opacity="0.85" />

        {/* Valley snow ground */}
        <path d="M0,450 Q340,400 660,440 T1200,430 L1200,700 L0,700 Z" fill="#B8CCE0" opacity="0.92" />
        <path d="M0,515 Q420,475 780,520 T1200,500 L1200,700 L0,700 Z" fill="#D5E3F0" />

        {/* Curved valley road */}
        <path
          d="M150,510 Q460,390 780,460 T1060,445"
          fill="none"
          stroke="#1B324B"
          strokeWidth="36"
          strokeLinecap="round"
        />
        <path
          d="M150,510 Q460,390 780,460 T1060,445"
          fill="none"
          stroke="#69DDF5"
          strokeWidth="3"
          strokeDasharray="10 10"
          opacity={showNetwork ? 0.95 : 0.45}
        />

        {/* Collection Depot (left) */}
        <g transform="translate(115, 435)">
          <rect x="0" y="25" width="90" height="52" rx="4" fill="#16314C" stroke="#2A4058" />
          <polygon points="-8,26 45,-6 98,26" fill="#E6F0FA" />
          <rect x="16" y="42" width="22" height="20" rx="2" fill="#FFAD55" />
          <rect x="50" y="42" width="24" height="35" rx="2" fill="#0B192C" />
        </g>

        {/* Shelters A & B (right) */}
        <circle cx="885" cy="450" r="130" fill="url(#wr-warm-glow)" />
        <g transform="translate(790, 415)">
          <rect x="0" y="22" width="66" height="44" rx="3" fill="#142C46" />
          <polygon points="-6,24 33,-2 72,24" fill="#F1F5F9" />
          <rect x="22" y="36" width="20" height="18" rx="2" fill={warmth > 0.35 ? "#FFAD55" : "#69DDF5"} />
        </g>
        <g transform="translate(920, 438)">
          <rect x="0" y="22" width="66" height="44" rx="3" fill="#142C46" />
          <polygon points="-6,24 33,-2 72,24" fill="#F1F5F9" />
          <rect x="22" y="36" width="20" height="18" rx="2" fill={warmth > 0.55 ? "#FFAD55" : "#69DDF5"} />
        </g>

        {/* Relief Vehicle */}
        <g transform={`translate(${vanX}, ${vanY})`}>
          <rect x="-26" y="-18" width="52" height="24" rx="5" fill="#FFAD55" />
          <rect x="12" y="-13" width="12" height="10" rx="2" fill="#0B192C" />
          <circle cx="-14" cy="8" r="6" fill="#0B192C" />
          <circle cx="14" cy="8" r="6" fill="#0B192C" />
        </g>

        {/* Scene 6 Network Transformation Overlay */}
        {showNetwork && (
          <g>
            <line x1="160" y1="450" x2="540" y2="330" stroke="#69DDF5" strokeWidth="3" />
            <line x1="540" y1="330" x2="823" y2="415" stroke="#69DDF5" strokeWidth="3" />
            <line x1="540" y1="330" x2="953" y2="438" stroke="#FFAD55" strokeWidth="3" />
            <circle cx="540" cy="330" r="10" fill="#FFAD55" />
            <circle cx="823" cy="415" r="9" fill="#69DDF5" />
            <circle cx="953" cy="438" r="9" fill="#FFAD55" />
          </g>
        )}

        {/* Ambient static snowflakes */}
        {[
          [90, 80], [210, 120], [340, 70], [490, 110], [640, 60], [790, 130],
          [920, 80], [1080, 120], [160, 260], [420, 290], [740, 250], [1040, 270],
        ].map(([cx, cy], idx) => (
          <circle key={idx} cx={cx} cy={cy} r={idx % 2 === 0 ? 2.5 : 1.7} fill="#F1F5F9" opacity="0.65" />
        ))}
      </svg>

      {reason && (
        <div
          style={{
            position: "fixed",
            bottom: 14,
            left: 14,
            zIndex: 25,
            padding: "6px 10px",
            borderRadius: 8,
            background: "rgba(7, 17, 31, 0.86)",
            border: "1px solid var(--wr-line)",
            fontSize: 11,
            color: "var(--wr-muted)",
          }}
        >
          {reason}
        </div>
      )}
    </div>
  );
}
