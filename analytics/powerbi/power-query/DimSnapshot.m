let
    Separator = if Text.Contains(SourceFolder, "\") then "\" else "/",
    Raw = if UseCsv then
        Table.PromoteHeaders(Csv.Document(File.Contents(SourceFolder & Separator & "csv" & Separator & "DimSnapshot.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]), [PromoteAllScalars=true])
        else Excel.Workbook(File.Contents(SourceFolder & Separator & "SubLedger_Finance_Data.xlsx"), null, true){[Item="DimSnapshot",Kind="Table"]}[Data],
    Selected = Table.SelectColumns(Raw, {"SnapshotDate", "RefreshUTC"}, MissingField.Error),
    Cleaned = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (col) => {col, (v) => if v is text then (if Text.Trim(v) = "" then null else Text.Trim(v)) else v})),
    Typed = Table.TransformColumnTypes(Cleaned, {{"SnapshotDate", type date}, {"RefreshUTC", type text}}, "en-AU"),
    Invalid = Table.SelectRows(Typed, each [SnapshotDate] = null or [RefreshUTC] = null or [RefreshUTC] = ""),
    Checked = if Table.IsEmpty(Invalid) then Typed else error "Invalid or missing DimSnapshot field",
    UniqueKeys = if Table.RowCount(Checked) = Table.RowCount(Table.Distinct(Checked, {"SnapshotDate"})) then Checked else error "Duplicate DimSnapshot key"
in
    UniqueKeys
