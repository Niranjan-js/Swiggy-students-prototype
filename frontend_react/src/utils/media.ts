import type { DishRec } from "../types";

export function dishImageSrc(dish: Pick<DishRec, "name" | "category" | "cuisine">): string {
  const n = `${dish.name} ${dish.category || ""} ${dish.cuisine || ""}`.toLowerCase();
  if (
    n.includes("dosa") ||
    n.includes("uttapam") ||
    n.includes("idli") ||
    n.includes("vada") ||
    n.includes("wrap") ||
    n.includes("roll") ||
    n.includes("kathi") ||
    n.includes("chilla") ||
    n.includes("sandwich")
  ) {
    return "/assets/dish-wrap-dosa.svg";
  }
  if (
    n.includes("shake") ||
    n.includes("smoothie") ||
    n.includes("parfait") ||
    n.includes("coffee") ||
    n.includes("curd") ||
    n.includes("yogurt") ||
    n.includes("lassi")
  ) {
    return "/assets/dish-protein-shake.svg";
  }
  if (
    n.includes("biryani") ||
    n.includes("thali") ||
    n.includes("tiffin") ||
    n.includes("phulka") ||
    n.includes("roti") ||
    n.includes("dal") ||
    n.includes("khichdi") ||
    n.includes("meals")
  ) {
    return "/assets/dish-biryani-thali.svg";
  }
  if (n.includes("soya") || n.includes("tofu") || n.includes("pulao") || n.includes("sattu") || n.includes("quinoa")) {
    return "/assets/dish-tofu-bowl.svg";
  }
  return "/assets/dish-paneer-bowl.jpg";
}
