const XLSX = require('xlsx');
const path = require('path');

const files = [
    'DATA WEB.xlsx',
    'DATA WEB MILWAUKEE.xlsx'
];

files.forEach(file => {
    const filePath = path.resolve(__dirname, 'inventario-truper-source', file); // Adjust path if needed or assume running from root
    try {
        console.log(`\n--- Inspecting ${file} ---`);
        const workbook = XLSX.readFile(filePath);
        console.log("Sheets:", workbook.SheetNames);

        workbook.SheetNames.forEach(sheetName => {
            const sheet = workbook.Sheets[sheetName];
            if (!sheet['!ref']) {
                console.log(`  Sheet: ${sheetName} is empty.`);
                return;
            }
            const range = XLSX.utils.decode_range(sheet['!ref']);
            console.log(`  Sheet: ${sheetName}, Rows: ${range.e.r + 1}`);

            // Peek at first few rows
            const data = XLSX.utils.sheet_to_json(sheet, { header: "A", range: 0, defval: null });
            if (data.length > 0) {
                console.log('  First row:', JSON.stringify(data[0]));
                // Try to find headers or data structure
                // Assuming row 0 might be headers if not using "A"
                 const firstRow = data[0];
                 console.log("  Row 0 Keys:", Object.keys(firstRow).join(', '));
                 
                 // detailed look at first 3 rows
                 for(let i=0; i<Math.min(3, data.length); i++) {
                     console.log(`  Row ${i}:`, JSON.stringify(data[i]));
                 }
            }
        });

    } catch (e) {
        console.error(`Error reading ${file}:`, e.message);
    }
});
