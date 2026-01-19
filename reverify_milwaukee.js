const XLSX = require('xlsx');
const path = require('path');

const filePath = path.resolve('../DATAWEB MILLWAUKEE.xlsx');

try {
    const workbook = XLSX.readFile(filePath);
    const sheetName = workbook.SheetNames[0];
    const sheet = workbook.Sheets[sheetName];

    // Force full range decoding
    const range = XLSX.utils.decode_range(sheet['!ref']);
    console.log(`Sheet: ${sheetName}`);
    console.log(`Range: ${sheet['!ref']} (Rows ${range.s.r} to ${range.e.r})`);

    const data = XLSX.utils.sheet_to_json(sheet, { header: "A", defval: "" });

    console.log(`Total Rows Found (including header): ${data.length}`);

    if (data.length === 0) {
        console.log("JSON conversion returned 0 rows.");
    } else {
        console.log("First 3 rows of data:");
        data.slice(0, 3).forEach((row, idx) => {
            console.log(`Row ${idx + 1}:`, JSON.stringify(row));
        });
    }

} catch (e) {
    console.error("Error:", e.message);
}
