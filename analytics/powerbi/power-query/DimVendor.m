let
    Separator = if Text.Contains(SourceFolder, "\") then "\" else "/",
    Raw = if UseCsv then
        Table.PromoteHeaders(Csv.Document(File.Contents(SourceFolder & Separator & "csv" & Separator & "DimVendor.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]), [PromoteAllScalars=true])
        else Excel.Workbook(File.Contents(SourceFolder & Separator & "SubLedger_Finance_Data.xlsx"), null, true){[Item="DimVendor",Kind="Table"]}[Data],
    Selected = Table.SelectColumns(Raw, {"VendorKey", "Vendor"}, MissingField.Error),
    Cleaned = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (col) => {col, (v) => if v is text then (if Text.Trim(v) = "" then null else Text.Trim(v)) else v})),
    Typed = Table.TransformColumnTypes(Cleaned, {{"VendorKey", type text}, {"Vendor", type text}}, "en-AU"),
    Invalid = Table.SelectRows(Typed, each [VendorKey] = null or [Vendor] = null or [VendorKey] = "" or [Vendor] = ""),
    Checked = if Table.IsEmpty(Invalid) then Typed else error "Invalid or missing DimVendor field",
    UniqueKeys = if Table.RowCount(Checked) = Table.RowCount(Table.Distinct(Checked, {"VendorKey"})) then Checked else error "Duplicate DimVendor key"
in
    UniqueKeys
