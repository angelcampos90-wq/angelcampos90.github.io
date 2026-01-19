const XLSX = require('xlsx');
const path = require('path');

const filePath = path.resolve('../DATAWEB DEWALT.xlsx');
const workbook = XLSX.readFile(filePath);
const sheet = workbook.Sheets['Hoja1'];
const data = XLSX.utils.sheet_to_json(sheet, { header: "A", range: 0, defval: null });

console.log("Checking Part Numbers in DATAWEB DEWALT.xlsx (Hoja1):");
for (let i = 1; i < 10; i++) { // Skip header
    if (data[i]) {
        console.log(`Row ${i + 1}: Part=${data[i]['D']}, Desc=${data[i]['E'] || 'N/A'}`);
    }
}
