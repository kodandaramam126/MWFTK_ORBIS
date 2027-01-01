// The three places the home page leads to, one per planet. The films and pictures are decoration only: never simulation output.
// They come from the team's media host, as the previous home page's did. A local copy can replace them for an offline demonstration:
// put the files in frontend/public/media/home and set VITE_VYOMA_HOME_MEDIA=/media/home. Without any media the page still works.
const BASE = (import.meta.env.VITE_VYOMA_HOME_MEDIA as string | undefined) ?? "https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P";

export type PlanetKey = "earth" | "mars" | "venus";
export interface Place { title: string; eyebrow: string; lede: string; cta: string; route: string; film: string; still: string; ball: string; colours: { glow: string; land: string; a: string; b: string } }

export const ORDER: PlanetKey[] = ["earth", "mars", "venus"];
export const PLACES: Record<PlanetKey, Place> = {
  earth: { title: "PROTECT", eyebrow: "GROUND STATION", cta: "OPEN GROUND STATION", route: "/ground-station",
    lede: "See which objects will pass close to a satellite, what it can still do about them, and how long there is to decide.",
    film: `${BASE}/hf_20260827_202422_3ffb4889-c520-432d-8458-038009eb40df.mp4`, still: `${BASE}/hf_20260827_202133_508c64b8-a31e-4290-bdfc-1187df70e0a6.png`, ball: `${BASE}/hf_20260827_202005_3346cc4d-ec3b-44ab-825c-b18e49f5021a.png`,
    colours: { glow: "#3c93ea", land: "#0d2b52", a: "#7fc0ff", b: "#14508f" } },
  mars: { title: "SIMULATE", eyebrow: "SPACE SIMULATOR", cta: "OPEN SIMULATOR", route: "/simulator",
    lede: "Fly around the Earth among real satellites and debris, moving live along their published orbits.",
    film: `${BASE}/hf_20260827_202422_51eae59a-2459-4c84-907c-cc5edfe5fea7.mp4`, still: `${BASE}/hf_20260827_202133_0ba6de7c-285d-43dc-b7ab-8c54c73707cb.png`, ball: `${BASE}/hf_20260827_202018_3d559490-f613-4ed7-a3bb-3b7e9fc90fb8.png`,
    colours: { glow: "#d9743a", land: "#4a1f0e", a: "#f0a06a", b: "#8a3a17" } },
  venus: { title: "EXPLORE", eyebrow: "MADE-UP EXAMPLES", cta: "TRY AN EXAMPLE", route: "/ground-station/explore",
    lede: "Change the warning time, the engine or the uncertainty, and watch the possible escape routes open and close.",
    film: `${BASE}/hf_20260827_202422_b211cd74-013b-4dd3-bfd0-64491d8696fa.mp4`, still: `${BASE}/hf_20260827_202133_cf55d1d8-7b59-4a64-80da-d72052ae974e.png`, ball: `${BASE}/hf_20260827_202012_640b239a-d08a-4200-adb2-741bbe129ac8.png`,
    colours: { glow: "#e3c48a", land: "#4b3b20", a: "#f5e2b8", b: "#a07c45" } },
};
/** The two planets beside the button: whichever are not featured, always in the same order. */
export const beside = (k: PlanetKey) => ORDER.filter((p) => p !== k) as [PlanetKey, PlanetKey];
