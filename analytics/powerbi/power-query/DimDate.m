let
    Separator = if Text.Contains(SourceFolder, "\") then "\" else "/",
    Raw = if UseCsv then
        Table.PromoteHeaders(Csv.Document(File.Contents(SourceFolder & Separator & "csv" & Separator & "DimDate.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]), [PromoteAllScalars=true])
        else Excel.Workbook(File.Contents(SourceFolder & Separator & "SubLedger_Finance_Data.xlsx"), null, true){[Item="DimDate",Kind="Table"]}[Data],
    Selected = Table.SelectColumns(Raw, {"DueDate", "MonthStart", "DaysAhead"}, MissingField.Error),
    Cleaned = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (col) => {col, (v) => if v is text then (if Text.Trim(v) = "" then null else Text.Trim(v)) else v})),
    Typed = Table.TransformColumnTypes(Cleaned, {{"DueDate", type date}, {"MonthStart", type date}, {"DaysAhead", Int64.Type}}, "en-AU"),
    Invalid = Table.SelectRows(Typed, each [DueDate] = null or [MonthStart] = null or [DaysAhead] = null or [DaysAhead] < 0),
    Checked = if Table.IsEmpty(Invalid) then Typed else error "Invalid or missing DimDate field",
    UniqueKeys = if Table.RowCount(Checked) = Table.RowCount(Table.Distinct(Checked, {"DueDate"})) then Checked else error "Duplicate DimDate key"
in
    UniqueKeys
