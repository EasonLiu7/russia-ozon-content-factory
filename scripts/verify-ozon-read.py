from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ozon_provider import OzonReadOnlyClient  # type: ignore[import-not-found]  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--category-id")
    parser.add_argument("--type-id")
    arguments = parser.parse_args()
    client = OzonReadOnlyClient(
        base_url="https://api-seller.ozon.ru",
        client_id=Path("/etc/guangxu-erp/ozon-client-id").read_text().strip(),
        api_key=Path("/etc/guangxu-erp/ozon-api-key").read_text().strip(),
        store_reference="ozon-test",
    )
    if arguments.category_id and arguments.type_id:
        snapshot = client.validate_target(
            store_reference="ozon-test",
            description_category_id=arguments.category_id,
            type_id=arguments.type_id,
        )
    else:
        snapshot = client.connection_snapshot()
    print("CONNECTED=true")
    print(f"SELLER_ID_PRESENT={snapshot.seller_id is not None}")
    print(f"SELLER_NAME={snapshot.seller_name}")
    print(f"WAREHOUSE_COUNT={snapshot.warehouse_count}")
    if snapshot.description_category_id:
        print(f"DESCRIPTION_CATEGORY_ID={snapshot.description_category_id}")
        print(f"TYPE_ID={snapshot.type_id}")
        print(f"CATEGORY_NAME={snapshot.category_name}")
    print("EXTERNAL_WRITE=false")


if __name__ == "__main__":
    main()
