import asyncio
import unittest
from unittest import mock

from piratepacer.client import PirateClient
from piratepacer.utils import XYZ

HERE = XYZ(0, 0, 0)
FAR = XYZ(5000, 0, 0)


class ShopPromptTests(unittest.TestCase):
    def ask(self, behavior, target):
        client = PirateClient.__new__(PirateClient)
        entity = mock.Mock(gid=1, position=HERE)
        entity._source.behaviors.return_value = [mock.Mock(address=8)]
        client.classes = mock.Mock()
        client.classes.of.return_value = [behavior]
        client.prompt_owners = mock.AsyncMock(return_value={1})
        client.entities = mock.AsyncMock(return_value=[entity])
        return asyncio.run(client.is_shop_prompt(target))

    def test_leaves_vendors_and_trainers_on_the_way_alone(self):
        for behavior in ("class VendorBehavior", "class TrainPlayerBehavior"):
            self.assertTrue(self.ask(behavior, FAR), behavior)

    def test_talks_to_a_trainer_the_quest_leads_to(self):
        self.assertFalse(self.ask("class TrainPlayerBehavior", HERE))

    def test_talks_to_everybody_else(self):
        self.assertFalse(self.ask("class MobileBehavior", FAR))


if __name__ == "__main__":
    unittest.main()
