let
    Separator = if Text.Contains(SourceFolder, "\") then "\" else "/",
    Raw = if UseCsv then
        Table.PromoteHeaders(Csv.Document(File.Contents(SourceFolder & Separator & "csv" & Separator & "DimDepartment.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]), [PromoteAllScalars=true])
        else Excel.Workbook(File.Contents(SourceFolder & Separator & "SubLedger_Finance_Data.xlsx"), null, true){[Item="DimDepartment",Kind="Table"]}[Data],
    Selected = Table.SelectColumns(Raw, {"DepartmentKey", "Department"}, MissingField.Error),
    Cleaned = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (col) => {col, (v) => if v is text then (if Text.Trim(v) = "" then null else Text.Trim(v)) else v})),
    Typed = Table.TransformColumnTypes(Cleaned, {{"DepartmentKey", type text}, {"Department", type text}}, "en-AU"),
    Invalid = Table.SelectRows(Typed, each [DepartmentKey] = null or [Department] = null or [DepartmentKey] = "" or [Department] = ""),
    Checked = if Table.IsEmpty(Invalid) then Typed else error "Invalid or missing DimDepartment field",
    UniqueKeys = if Table.RowCount(Checked) = Table.RowCount(Table.Distinct(Checked, {"DepartmentKey"})) then Checked else error "Duplicate DimDepartment key"
in
    UniqueKeys
