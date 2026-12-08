export function isSafeRepositoryPath(value) {
  if (typeof value !== "string" || value.length === 0 || value.startsWith("/")) return false;
  if (value.includes("\\") || value.split("/").some((part) => part === ".." || part === "." || part === "")) return false;
  return !value.split("/").some((part) => part.startsWith("."));
}
