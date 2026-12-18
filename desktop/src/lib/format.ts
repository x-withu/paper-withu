export function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let idx = 0;
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024;
    idx += 1;
  }
  return `${value >= 100 || idx === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[idx]}`;
}

export function formatRelativeTime(iso: string | null): string {
  if (!iso) return "未同步";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const diffSec = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
  if (diffSec < 60) return "刚刚";
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)} 分钟前`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)} 小时前`;
  return `${Math.floor(diffSec / 86400)} 天前`;
}

export function formatVenueLabel(venue: string, year: number): string {
  return `${venue.toUpperCase()} ${year}`;
}

export const TIER_LABELS: Record<string, string> = {
  award: "Award",
  oral: "Oral",
  spotlight: "Spotlight",
  highlight: "Highlight",
  findings: "Findings",
  poster: "Poster",
  accept: "Accept",
};

/**
 * Low-saturation, neighboring warm earth-and-stone palette.
 * Differentiates paper tiers calmly without high-chroma neon contrast.
 */
export function tierBadgeClass(tier: string): string {
  switch (tier) {
    case "award":
      return "bg-[#F4E3DC] text-[#94472B] dark:bg-[#3A2720] dark:text-[#E5A48B]";
    case "oral":
      return "bg-[#F4EAE0] text-[#83542C] dark:bg-[#372C21] dark:text-[#DDB38A]";
    case "spotlight":
      return "bg-[#F3EEE0] text-[#755F31] dark:bg-[#343023] dark:text-[#D5C090]";
    case "highlight":
      return "bg-[#E9EFE7] text-[#4E5E49] dark:bg-[#282F27] dark:text-[#B2C0AC]";
    case "findings":
      return "bg-[#EFEBE6] text-[#63564C] dark:bg-[#302C29] dark:text-[#C2B6AC]";
    default:
      return "bg-[#EFEEE9] text-[#63605A] dark:bg-[#2B2A27] dark:text-[#A8A49C]";
  }
}
