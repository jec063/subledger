let
    Slash = if Text.Contains(SourceFolder,"\") then "\" else "/",
    Raw = Csv.Document(File.Contents(SourceFolder & Slash & "erp" & Slash & "variance.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Rows = Table.PromoteHeaders(Raw, [PromoteAllScalars=true]),
    Typed = Table.TransformColumnTypes(Rows, {{"org",type text},{"currency",type text},{"code",type text},{"bill",type date},{"supplier",type text},{"center",type text},{"ids",type text},{"expected",Currency.Type},{"actual",Currency.Type},{"tax",Currency.Type},{"outstanding",Currency.Type},{"variance",Currency.Type}}, "en-AU"),
    Invalid = Table.SelectRows(Typed, each [currency]<>"AUD" or [org]<>"f5b85039-8d7e-5ef6-b748-a3a88f90beea" or [bill]=null or [actual]-[expected]<>[variance]),
    Checked = if Table.IsEmpty(Invalid) and Table.RowCount(Table.Distinct(Typed,{"org","currency","code","bill"}))=Table.RowCount(Typed) then Typed else error "ERP scope, key or variance failed",
    Month = Table.AddColumn(Checked, "ServiceMonth", each Date.StartOfMonth([bill]), type date)
in
    Month
