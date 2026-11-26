# raw/

Source CSVs for the pipeline. **Not tracked by git** (about 2.2 GB); the canonical copy lives in S3:

```
s3://<your-bucket>/raw/
  restaurant/restaurant.csv
  users/users.csv
  food/food.csv
  menu/menu.csv
  orders/orders.csv            (~10M rows, 1.2 GB)
  order_items/order_items.csv  (~23M rows, 0.9 GB)
  reviews/reviews.csv
```

Snowflake reads them through the external stage `ZOMATO.RAW.ZOMATO_RAW_STAGE`
(see `infra/snowflake/03_stage_and_formats.sql` and `05_copy_into.sql`).
