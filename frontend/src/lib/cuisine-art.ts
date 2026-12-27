export function getCuisineImage(cuisine?: string | null): string {
  const map: Record<string, string> = {
    "South Indian": "/images/south-indian.svg",
    "North Indian": "/images/north-indian.svg",
    "Biryani": "/images/biryani.svg",
    "Chinese": "/images/chinese.svg",
    "Street Food": "/images/street-food.svg",
    "Healthy": "/images/healthy.svg",
    "Desserts": "/images/desserts.svg",
    "Seafood": "/images/seafood.svg",
  };
  return map[cuisine || ""] || "/images/south-indian.svg";
}
