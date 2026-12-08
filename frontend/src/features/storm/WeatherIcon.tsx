import {
  Cloud,
  CloudDrizzle,
  CloudFog,
  CloudLightning,
  CloudMoon,
  CloudRain,
  CloudSnow,
  CloudSun,
  Moon,
  Sun,
} from "lucide-react";
import type { WeatherKind } from "./intel";

const icons = {
  clear: Sun,
  "mostly-clear": Sun,
  partly: CloudSun,
  cloud: Cloud,
  fog: CloudFog,
  drizzle: CloudDrizzle,
  rain: CloudRain,
  sleet: CloudSnow,
  snow: CloudSnow,
  storm: CloudLightning,
} as const;

export default function WeatherIcon({
  kind,
  night = false,
  size = 18,
  className,
}: {
  kind: WeatherKind;
  night?: boolean;
  size?: number;
  className?: string;
}) {
  if (night && kind === "clear") {
    const Night = Moon;
    return <Night size={size} className={className} aria-hidden="true" />;
  }
  if (night && kind === "mostly-clear") {
    return <CloudMoon size={size} className={className} aria-hidden="true" />;
  }
  const Icon = icons[kind];
  return <Icon size={size} className={className} aria-hidden="true" />;
}
