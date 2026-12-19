import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from wizwalker.combat.card import CombatCard
from wizwalker.combat.handler import CombatHandler
from wizwalker.memory import WindowFlags
from wizwalker.mouse_handler import MouseHandler


class EnchantTests(unittest.IsolatedAsyncioTestCase):
    async def test_unchanged_hand_is_not_success(self):
        handler = SimpleNamespace(get_num_card_windows=AsyncMock(side_effect=[7, 7, 6]))
        card = CombatCard(handler, None)
        with patch('wizwalker.combat.card.asyncio.sleep', new=AsyncMock()) as sleep:
            self.assertTrue(await card._wait_cards_below(7))
        self.assertEqual(sleep.await_count, 2)

    async def test_failed_click_reports_failure(self):
        handler = SimpleNamespace(get_num_card_windows=AsyncMock(return_value=7))
        self.assertFalse(await CombatCard(handler, None)._wait_cards_below(7, timeout=0))

    async def test_count_rereads_visibility_without_spell_reads(self):
        window = SimpleNamespace(flags=AsyncMock(side_effect=[WindowFlags.visible, WindowFlags(0)]))
        handler = CombatHandler(SimpleNamespace())
        handler._spell_check_boxes = [window]
        self.assertEqual(await handler.get_num_card_windows(), 1)
        self.assertEqual(await handler.get_num_card_windows(), 0)

    async def test_second_enchant_uses_new_identities_and_centered_positions(self):
        class Slot:
            def __init__(self, name, x):
                self.spell = name
                self.x = x
                self.visible = True

            async def flags(self):
                return WindowFlags.visible if self.visible else WindowFlags(0)

            async def scale_to_client(self):
                return SimpleNamespace(center=lambda: (self.x, 50))

            async def maybe_graphical_spell(self):
                return SimpleNamespace(spell_template=AsyncMock(return_value=SimpleNamespace(
                    name=AsyncMock(return_value=self.spell))))

        slots = [Slot(name, x) for name, x in zip(
            ['enchant1', 'attack1', 'enchant2', 'attack2'], [100, 200, 300, 400])]
        clicks = []

        async def click(x, y):
            clicks.append((x, y))
            if len(clicks) == 2:
                # The same UI slots now contain different cards at new positions.
                for slot, name, pos in zip(slots, ['enchanted1', 'enchant2', 'attack2'], [150, 250, 350]):
                    slot.spell, slot.x = name, pos
                slots[3].visible = False
            elif len(clicks) == 4:
                slots[0].spell, slots[0].x = 'enchanted1', 200
                slots[1].spell, slots[1].x = 'enchanted2', 300
                slots[2].visible = False

        mouse = SimpleNamespace(click=click)
        async def click_window(window):
            await MouseHandler.click_window(mouse, window)
        mouse.click_window = click_window
        handler = CombatHandler(SimpleNamespace(mouse_handler=mouse))
        handler._spell_check_boxes = slots[::-1]

        with patch('wizwalker.combat.card.asyncio.sleep', new=AsyncMock()) as sleep:
            for source, target in [('enchant1', 'attack1'), ('enchant2', 'attack2')]:
                hand = {await card.name(): card for card in await handler.get_cards()}
                self.assertTrue(await hand[source].cast(hand[target], sleep_time=0.4))
        self.assertEqual(clicks, [(100, 50), (200, 50), (250, 50), (350, 50)])
        self.assertEqual([await c.name() for c in await handler.get_cards()], ['enchanted1', 'enchanted2'])
        # Selection pacing and recentering delay remain, without a hover delay.
        self.assertEqual(sleep.await_count, 4)


class SprintyEnchantTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_enchant_returns_without_retrying_stale_card(self):
        from wizwalker.extensions.wizsprinter import sprinty_combat as combat
        from wizwalker.extensions.wizsprinter.combat_backends.combat_api import Move, MoveConfig, NamedSpell
        handler = combat.SprintyCombat.__new__(combat.SprintyCombat)
        handler.config = SimpleNamespace(cast_time=0.2)
        handler.cur_card_count = 4
        source = SimpleNamespace(cast=AsyncMock(return_value=False))
        target = SimpleNamespace(is_enchanted=AsyncMock(return_value=False))
        handler.try_get_config_target = AsyncMock(return_value=NamedSpell('attack'))
        handler.try_get_spell = AsyncMock(side_effect=[source, source, [target]])
        with patch.object(combat, '_DEBUG', False), \
             patch.object(combat, 'card_requires_target_selection', new=AsyncMock(return_value=False)), \
             patch.object(combat, 'card_is_multi_target', new=AsyncMock(return_value=False)):
            with self.assertRaises(combat.CombatActionFailed):
                await handler.try_execute_config(MoveConfig(
                    [Move(NamedSpell('enchant')), Move(NamedSpell('attack'))], [None, None]))
        source.cast.assert_awaited_once_with(target, sleep_time=0.4)
        self.assertEqual(handler.cur_card_count, 4)

    async def test_disabled_debug_does_not_read_hand_names_at_round_start(self):
        from wizwalker.extensions.wizsprinter import sprinty_combat as combat
        class StopRound(Exception):
            pass
        handler = combat.SprintyCombat.__new__(combat.SprintyCombat)
        handler.client = SimpleNamespace(mouse_handler=AsyncMock())
        handler.config = SimpleNamespace(attach_combat=lambda _: None)
        handler.round_number = AsyncMock(return_value=1)
        handler.get_castable_cards = AsyncMock()
        handler.get_cards = AsyncMock(return_value=[])
        handler.get_num_card_windows = AsyncMock(return_value=0)
        handler.get_card_counts = AsyncMock(side_effect=StopRound)
        with patch.object(combat, '_DEBUG', False), self.assertRaises(StopRound):
            await handler.handle_round()
        handler.get_castable_cards.assert_not_awaited()

    async def test_failed_normal_cast_is_not_success(self):
        from wizwalker.extensions.wizsprinter import sprinty_combat as combat
        from wizwalker.extensions.wizsprinter.combat_backends.combat_api import Move, MoveConfig, NamedSpell
        handler = combat.SprintyCombat.__new__(combat.SprintyCombat)
        handler.config = SimpleNamespace(cast_time=0.2)
        source = SimpleNamespace(cast=AsyncMock(), _wait_cards_below=AsyncMock(return_value=False))
        handler.try_get_config_target = AsyncMock(return_value=None)
        handler.try_get_spell = AsyncMock(side_effect=[source, source])
        handler.get_num_card_windows = AsyncMock(return_value=4)
        with patch.object(combat, '_DEBUG', False), \
             patch.object(combat, 'card_requires_target_selection', new=AsyncMock(return_value=False)), \
             patch.object(combat, 'card_is_multi_target', new=AsyncMock(return_value=False)):
            with self.assertRaises(combat.CombatActionFailed):
                await handler.try_execute_config(MoveConfig(Move(NamedSpell('attack'))))
        source.cast.assert_awaited_once()
        source._wait_cards_below.assert_awaited_once_with(4)

    async def test_hand_discovery_does_not_scan_entire_ui(self):
        names = ['WorldView', 'PlanningPhase', 'Alignment', 'PlanningPhaseSubWindow', 'SpellSelection', 'Hand']
        nodes = [SimpleNamespace(get_child_by_name=AsyncMock()) for _ in range(7)]
        for parent, child in zip(nodes, nodes[1:]):
            parent.get_child_by_name.return_value = child
        card = SimpleNamespace(name=AsyncMock(return_value='Card1'))
        nodes[-1].get_windows_with_type = AsyncMock(return_value=[card])
        handler = CombatHandler(SimpleNamespace(root_window=nodes[0]))
        self.assertEqual(await handler._get_card_windows(), [card])
        self.assertEqual(await handler._get_card_windows(), [card])
        for node, name in zip(nodes, names):
            node.get_child_by_name.assert_awaited_once_with(name)
        nodes[-1].get_windows_with_type.assert_awaited_once_with('SpellCheckBox')
