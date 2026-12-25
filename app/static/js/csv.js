const quote = (value) => (/[",\r\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value);

export const COLUMNS = ["name", "address", "phone"];

export const isBlank = (row) => COLUMNS.every((column) => !row[column].trim());

export function toCsvFile(rows, filename) {
  const lines = rows.map((row) => COLUMNS.map((column) => quote(row[column])).join(","));
  return new File([[COLUMNS.join(","), ...lines].join("\n")], filename, { type: "text/csv" });
}
