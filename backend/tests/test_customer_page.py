"""Customer Database page: the list is kept for 2 minutes, but never when it must be fresh. No database needed."""
import asyncio
import os
import sys
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql://unused@localhost:5432/unused")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from whole_app import server  # noqa: E402

builds = []


class Db:
    async def fetch(self, *a):
        return []

    async def fetchval(self, *a):
        return 0

    async def executemany(self, *a):
        return None


async def no_orders():
    return []


def build(*a):
    builds.append(1)
    return [{"name": f"Test {len(builds)}", "address": "", "city": "", "state": "", "region": "", "order_ids": [], "phone": "",
             "category": "normal", "suspicious": False}]


class Upload:
    filename = "returns.csv"

    async def read(self):
        return b"Order ID,Status\n100000000000000001,RTO\n"


server.db = lambda: Db()
server.load_all_orders = no_orders
server.customers.build = build


async def main():
    page = lambda q="": server.customer_database(q=q)  # noqa: E731
    a = await asyncio.gather(page(), page("t"), page("te"))
    assert len(builds) == 1 and all(x["total"] == 1 for x in a), ("typing builds the list once", builds)
    await server.customer_list()
    assert len(builds) == 2, "a label download always builds a new one"
    assert (await page())["customers"][0]["name"] == "Test 2", "and the page then shows that newer one"
    server._customers["at"] -= server.CUSTOMER_LIST_S + 1
    await page()
    assert len(builds) == 3, "older than 2 minutes: built again"
    await server.upload_customer_returns(Upload())
    await page()
    assert len(builds) == 4, "new returns show straight away"
    print("5 checks passed")


asyncio.run(main())
