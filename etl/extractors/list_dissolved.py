from etl.extractors.gcis_name_lookup import query_by_status

if __name__ == "__main__":
    rows = query_by_status("股份", "04")[:10]
    for r in rows:
        print(r["Business_Accounting_NO"], r["Company_Name"], r["Company_Status_Desc"])