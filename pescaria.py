"""
Pescaria — Jogo 2D combinando:
1. Geração Procedural: Perlin Noise 2D (fBm) para ilhas, praias e oceanos navegáveis.
2. Pathfinding: Algoritmo A* (terrestre para o pescador e aquático para os peixes).
3. Kinematics: FABRIK (Inverse Kinematics) nas 4 pernas e na vara de pescar articulada.

Requisito: pip install pygame
"""

import heapq
import math
import random
import pygame

# --- Configurações Gerais
COLS, ROWS = 32, 22
TILE = 28
HUD_H = 58
WIDTH, HEIGHT = COLS * TILE, ROWS * TILE + HUD_H
FPS = 60

# Tipos de terreno
WATER_DEEP = 0
WATER_SHALLOW = 1
SAND = 2
GRASS = 3
MOUNTAIN = 4

BIOME_COLORS = {
    WATER_DEEP: (22, 62, 102),
    WATER_SHALLOW: (44, 114, 158),
    SAND: (224, 198, 138),
    GRASS: (78, 144, 86),
    MOUNTAIN: (72, 74, 86),
}


class PerlinNoise2D:
    def __init__(self, seed):
        rng = random.Random(seed)
        p = list(range(256))
        rng.shuffle(p)
        self.perm = p * 2

    @staticmethod
    def _fade(t):
        return t * t * t * (t * (t * 6 - 15) + 10)

    @staticmethod
    def _lerp(a, b, t):
        return a + t * (b - a)

    @staticmethod
    def _grad(hash_val, x, y):
        h = hash_val & 7
        u = x if h < 4 else y
        v = y if h < 4 else x
        return (u if (h & 1) == 0 else -u) + (v if (h & 2) == 0 else -v)

    def noise(self, x, y):
        xi = int(math.floor(x)) & 255
        yi = int(math.floor(y)) & 255
        xf = x - math.floor(x)
        yf = y - math.floor(y)

        u = self._fade(xf)
        v = self._fade(yf)

        aa = self.perm[self.perm[xi] + yi]
        ab = self.perm[self.perm[xi] + yi + 1]
        ba = self.perm[self.perm[xi + 1] + yi]
        bb = self.perm[self.perm[xi + 1] + yi + 1]

        x1 = self._lerp(self._grad(aa, xf, yf), self._grad(ba, xf - 1, yf), u)
        x2 = self._lerp(self._grad(ab, xf, yf - 1), self._grad(bb, xf - 1, yf - 1), u)
        return (self._lerp(x1, x2, v) + 1.0) * 0.5

    def fbm(self, x, y, octaves=4):
        value = 0.0
        amp = 0.5
        freq = 1.0
        max_amp = 0.0
        for _ in range(octaves):
            value += self.noise(x * freq, y * freq) * amp
            max_amp += amp
            amp *= 0.5
            freq *= 2.0
        return value / max_amp

def astar(passable, start, goal):
    if start == goal:
        return [start]
    rows, cols = len(passable), len(passable[0])
    sx, sy = start
    gx, gy = goal
    if not (0 <= gx < cols and 0 <= gy < rows and passable[gy][gx]):
        return []

    open_heap = [(0.0, sx, sy)]
    came_from = {}
    g_score = {(sx, sy): 0.0}

    dirs = [
        (1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
        (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414),
    ]

    while open_heap:
        _, cx, cy = heapq.heappop(open_heap)
        if (cx, cy) == (gx, gy):
            path = [(cx, cy)]
            while (cx, cy) in came_from:
                cx, cy = came_from[(cx, cy)]
                path.append((cx, cy))
            path.reverse()
            return path

        curr_g = g_score[(cx, cy)]
        for dx, dy, cost in dirs:
            nx, ny = cx + dx, cy + dy
            if not (0 <= nx < cols and 0 <= ny < rows and passable[ny][nx]):
                continue
            if dx != 0 and dy != 0:
                if not (passable[cy][nx] and passable[ny][cx]):
                    continue

            tentative_g = curr_g + cost
            if tentative_g < g_score.get((nx, ny), float("inf")):
                came_from[(nx, ny)] = (cx, cy)
                g_score[(nx, ny)] = tentative_g
                dx_h, dy_h = abs(nx - gx), abs(ny - gy)
                h = max(dx_h, dy_h) + 0.414 * min(dx_h, dy_h)
                heapq.heappush(open_heap, (tentative_g + h, nx, ny))

    return []

class FABRIKChain:
    def __init__(self, origin, lengths):
        self.lengths = lengths
        self.total_length = sum(lengths)
        self.joints = [pygame.Vector2(origin) for _ in range(len(lengths) + 1)]
        for i, length in enumerate(lengths):
            self.joints[i + 1] = self.joints[i] + pygame.Vector2(length, 0)

    def solve(self, root, target, iterations=6):
        self.joints[0] = pygame.Vector2(root)
        dist = root.distance_to(target)

        if dist >= self.total_length:
            direction = (target - root).normalize() if dist > 1e-5 else pygame.Vector2(1, 0)
            for i, length in enumerate(self.lengths):
                self.joints[i + 1] = self.joints[i] + direction * length
            return

        for _ in range(iterations):
            self.joints[-1] = pygame.Vector2(target)
            for i in range(len(self.lengths) - 1, -1, -1):
                vec = self.joints[i] - self.joints[i + 1]
                d = vec.length()
                dir_vec = vec / d if d > 1e-5 else pygame.Vector2(1, 0)
                self.joints[i] = self.joints[i + 1] + dir_vec * self.lengths[i]

            self.joints[0] = pygame.Vector2(root)
            for i in range(len(self.lengths)):
                vec = self.joints[i + 1] - self.joints[i]
                d = vec.length()
                dir_vec = vec / d if d > 1e-5 else pygame.Vector2(1, 0)
                self.joints[i + 1] = self.joints[i] + dir_vec * self.lengths[i]


class World:
    def __init__(self, seed):
        self.seed = seed
        self.terrain = [[WATER_DEEP] * COLS for _ in range(ROWS)]
        self.land_walkable = [[False] * COLS for _ in range(ROWS)]
        self.water_swimmable = [[False] * COLS for _ in range(ROWS)]
        self.surface = pygame.Surface((COLS * TILE, ROWS * TILE))
        self.spawn_cell = (COLS // 2, ROWS // 2)
        self.water_cells = []
        self._generate()

    def _generate(self):
        cx, cy = COLS / 2.0, ROWS / 2.0

        for attempt in range(40):
            current_seed = self.seed + attempt
            perlin = PerlinNoise2D(current_seed)
            land_cells = []
            water_cells = []

            for y in range(ROWS):
                for x in range(COLS):
                    nx = (x - cx) / (COLS * 0.5)
                    ny = (y - cy) / (ROWS * 0.5)
                    radial = math.hypot(nx, ny)
                    # Peso radial ajustado para garantir ilha central e oceano ao redor
                    elevation = perlin.fbm(x * 0.11, y * 0.11, octaves=4) - (radial * 0.42) + 0.08

                    if elevation < 0.18:
                        biome = WATER_DEEP
                    elif elevation < 0.27:
                        biome = WATER_SHALLOW
                    elif elevation < 0.36:
                        biome = SAND
                    elif elevation < 0.56:
                        biome = GRASS
                    else:
                        biome = MOUNTAIN

                    self.terrain[y][x] = biome
                    is_land = biome in (SAND, GRASS)
                    is_water = biome in (WATER_DEEP, WATER_SHALLOW)
                    self.land_walkable[y][x] = is_land
                    self.water_swimmable[y][x] = is_water

                    if is_land:
                        land_cells.append((x, y))
                    elif is_water:
                        water_cells.append((x, y))

            if len(land_cells) >= 20 and len(water_cells) >= 35:
                self.seed = current_seed
                self.water_cells = water_cells
                shore_cells = [
                    c for c in land_cells
                    if any(
                        0 <= c[0] + dx < COLS and 0 <= c[1] + dy < ROWS and self.water_swimmable[c[1] + dy][c[0] + dx]
                        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                    )
                ]
                self.spawn_cell = shore_cells[0] if shore_cells else land_cells[0]
                self._render_terrain_cache()
                return

        # Fallback absoluto se nenhuma seed passar (cria ilha circular garantida)
        self.water_cells = []
        for y in range(ROWS):
            for x in range(COLS):
                d = math.hypot((x - cx) / 9.0, (y - cy) / 6.0)
                if d > 1.15:
                    biome = WATER_DEEP
                elif d > 0.95:
                    biome = WATER_SHALLOW
                elif d > 0.75:
                    biome = SAND
                else:
                    biome = GRASS
                self.terrain[y][x] = biome
                self.land_walkable[y][x] = biome in (SAND, GRASS)
                self.water_swimmable[y][x] = biome in (WATER_DEEP, WATER_SHALLOW)
                if self.water_swimmable[y][x]:
                    self.water_cells.append((x, y))
        self.spawn_cell = (int(cx) + 7, int(cy))
        self._render_terrain_cache()

    def _render_terrain_cache(self):
        rng = random.Random(self.seed)
        for y in range(ROWS):
            for x in range(COLS):
                biome = self.terrain[y][x]
                base = BIOME_COLORS[biome]
                shade = rng.randint(-6, 6)
                color = tuple(max(0, min(255, c + shade)) for c in base)
                rect = pygame.Rect(x * TILE, y * TILE, TILE, TILE)
                pygame.draw.rect(self.surface, color, rect)

                if biome == MOUNTAIN:
                    pygame.draw.polygon(
                        self.surface,
                        (98, 102, 116),
                        [
                            (rect.centerx, rect.top + 4),
                            (rect.left + 4, rect.bottom - 4),
                            (rect.right - 4, rect.bottom - 4),
                        ],
                    )
                elif biome == GRASS and rng.random() < 0.25:
                    pygame.draw.circle(self.surface, (96, 168, 104), rect.center, 2)
                elif biome == WATER_DEEP and rng.random() < 0.18:
                    pygame.draw.arc(
                        self.surface,
                        (38, 86, 134),
                        (rect.left + 4, rect.top + 8, TILE - 8, 8),
                        0,
                        math.pi,
                        1,
                    )


class Fish:
    def __init__(self, cell, is_rare=False):
        self.pos = pygame.Vector2((cell[0] + 0.5) * TILE, (cell[1] + 0.5) * TILE)
        self.vel = pygame.Vector2(1, 0)
        self.is_rare = is_rare
        self.base_speed = 68.0 if is_rare else 46.0
        self.path = []
        self.swim_phase = random.uniform(0, math.tau)
        self.hooked = False

    def update(self, dt, world, bobber_pos, bobber_busy):
        self.swim_phase += dt * (11.0 if self.hooked else 6.0)

        if self.hooked and bobber_pos is not None:
            wiggle = pygame.Vector2(math.cos(self.swim_phase * 2.2), math.sin(self.swim_phase * 2.7)) * 7.0
            self.pos = bobber_pos + wiggle
            self.vel = wiggle
            return False

        attracted = False
        if bobber_pos is not None and not bobber_busy:
            dist_to_bobber = self.pos.distance_to(bobber_pos)
            if dist_to_bobber < 120.0:
                attracted = True
                if dist_to_bobber < 11.0:
                    self.hooked = True
                    return True
                diff = bobber_pos - self.pos
                if diff.length_squared() > 1e-4:
                    direction = diff.normalize()
                    next_pos = self.pos + direction * (self.base_speed * 1.15) * dt
                    gx, gy = int(next_pos.x // TILE), int(next_pos.y // TILE)
                    if 0 <= gx < COLS and 0 <= gy < ROWS and world.water_swimmable[gy][gx]:
                        self.vel = direction
                        self.pos = next_pos
                        return False

        if not attracted:
            if not self.path:
                my_cell = (int(self.pos.x // TILE), int(self.pos.y // TILE))
                candidates = [c for c in world.water_cells if math.hypot(c[0] - my_cell[0], c[1] - my_cell[1]) > 5]
                if candidates:
                    goal = random.choice(candidates)
                    path = astar(world.water_swimmable, my_cell, goal)
                    if len(path) > 1:
                        self.path = path[1:]

            if self.path:
                nxt = self.path[0]
                target_px = pygame.Vector2((nxt[0] + 0.5) * TILE, (nxt[1] + 0.5) * TILE)
                diff = target_px - self.pos
                if diff.length() < 4.0:
                    self.path.pop(0)
                else:
                    self.vel = diff.normalize()
                    self.pos += self.vel * self.base_speed * dt

        return False

    def draw(self, screen, debug):
        if debug and len(self.path) > 1 and not self.hooked:
            pts = [(int((c[0] + 0.5) * TILE), int((c[1] + 0.5) * TILE)) for c in self.path]
            pygame.draw.lines(screen, (90, 210, 255), False, pts, 1)

        angle = math.atan2(self.vel.y, self.vel.x) if self.vel.length_squared() > 1e-4 else 0.0
        fwd = pygame.Vector2(math.cos(angle), math.sin(angle))
        side = pygame.Vector2(-fwd.y, fwd.x)
        tail_wag = math.sin(self.swim_phase) * 3.5

        body_color = (255, 195, 55) if self.is_rare else (255, 125, 85)
        fin_color = (255, 240, 150) if self.is_rare else (255, 185, 140)

        head = self.pos + fwd * 7
        tail_base = self.pos - fwd * 6
        tail_tip = self.pos - fwd * 12 + side * tail_wag
        left_fin = self.pos + side * 4.5
        right_fin = self.pos - side * 4.5

        pygame.draw.polygon(
            screen,
            fin_color,
            [
                (int(tail_base.x), int(tail_base.y)),
                (int((tail_tip + side * 3.5).x), int((tail_tip + side * 3.5).y)),
                (int((tail_tip - side * 3.5).x), int((tail_tip - side * 3.5).y)),
            ],
        )
        pygame.draw.polygon(
            screen,
            body_color,
            [
                (int(head.x), int(head.y)),
                (int(left_fin.x), int(left_fin.y)),
                (int(tail_base.x), int(tail_base.y)),
                (int(right_fin.x), int(right_fin.y)),
            ],
        )


class FisherPlayer:
    def __init__(self, x, y):
        self.pos = pygame.Vector2(x, y)
        self.vel = pygame.Vector2(0, 0)
        self.speed = 135.0
        self.radius = 9
        self.auto_path = []

        self.leg_offsets = [
            pygame.Vector2(13, -13),
            pygame.Vector2(13, 13),
            pygame.Vector2(-13, -13),
            pygame.Vector2(-13, 13),
        ]
        self.legs = [FABRIKChain(self.pos, [11.0, 12.0]) for _ in range(4)]
        self.foot_targets = [self.pos + off for off in self.leg_offsets]
        self.foot_anchors = [pygame.Vector2(t) for t in self.foot_targets]
        self.step_progress = [1.0] * 4
        self.step_start = [pygame.Vector2(t) for t in self.foot_targets]

        self.rod = FABRIKChain(self.pos, [11.0, 10.0, 9.0, 8.0])
        self.cast_range = 150.0
        self.bobber_pos = None
        self.hooked_fish = None
        self.bite_timer = 0.0

    def cast_or_reel(self, click_pos, world):
        if self.hooked_fish is not None:
            caught = self.hooked_fish
            self.hooked_fish = None
            self.bobber_pos = None
            return caught

        target = pygame.Vector2(click_pos)
        gx, gy = int(target.x // TILE), int(target.y // TILE)

        if self.bobber_pos is not None:
            if not (0 <= gx < COLS and 0 <= gy < ROWS and world.water_swimmable[gy][gx]):
                self.bobber_pos = None
                return None

        if 0 <= gx < COLS and 0 <= gy < ROWS and world.water_swimmable[gy][gx]:
            if self.pos.distance_to(target) <= self.cast_range:
                self.bobber_pos = target
                self.auto_path.clear()
        return None

    def update(self, dt, keys, world, mouse_pos):
        move = pygame.Vector2(
            (keys[pygame.K_RIGHT] or keys[pygame.K_d]) - (keys[pygame.K_LEFT] or keys[pygame.K_a]),
            (keys[pygame.K_DOWN] or keys[pygame.K_s]) - (keys[pygame.K_UP] or keys[pygame.K_w]),
        )

        if move.length_squared() > 0:
            self.auto_path.clear()
            move = move.normalize() * self.speed
        elif self.auto_path:
            next_cell = self.auto_path[0]
            target_px = pygame.Vector2((next_cell[0] + 0.5) * TILE, (next_cell[1] + 0.5) * TILE)
            diff = target_px - self.pos
            if diff.length() < 5.0:
                self.auto_path.pop(0)
            else:
                move = diff.normalize() * self.speed

        self.vel = move
        self._move_and_collide(self.vel * dt, world)

        if self.bobber_pos is not None and self.pos.distance_to(self.bobber_pos) > self.cast_range + 25.0:
            if self.hooked_fish:
                self.hooked_fish.hooked = False
                self.hooked_fish = None
            self.bobber_pos = None

        if self.hooked_fish is not None:
            self.bite_timer += dt
            if self.bite_timer > 3.5:
                self.hooked_fish.hooked = False
                self.hooked_fish = None
                self.bobber_pos = None
                self.bite_timer = 0.0

        self._update_ik(dt, pygame.Vector2(mouse_pos))

    def _move_and_collide(self, delta, world):
        new_x = self.pos.x + delta.x
        if self._can_occupy(new_x, self.pos.y, world):
            self.pos.x = new_x
        new_y = self.pos.y + delta.y
        if self._can_occupy(self.pos.x, new_y, world):
            self.pos.y = new_y

    def _can_occupy(self, x, y, world):
        r = self.radius - 2
        for ox in (-r, r):
            for oy in (-r, r):
                gx = int((x + ox) // TILE)
                gy = int((y + oy) // TILE)
                if not (0 <= gx < COLS and 0 <= gy < ROWS and world.land_walkable[gy][gx]):
                    return False
        return True

    def _update_ik(self, dt, mouse_pos):
        lead = self.vel * 0.14
        for i in range(4):
            ideal = self.pos + self.leg_offsets[i] + lead
            opposite = i ^ 1
            if (
                self.step_progress[i] >= 1.0
                and self.step_progress[opposite] >= 1.0
                and self.foot_anchors[i].distance_to(ideal) > 14.0
            ):
                self.step_start[i] = pygame.Vector2(self.foot_anchors[i])
                self.foot_targets[i] = ideal
                self.step_progress[i] = 0.0

            if self.step_progress[i] < 1.0:
                self.step_progress[i] = min(1.0, self.step_progress[i] + dt * 9.0)
                t = self.step_progress[i]
                pos = self.step_start[i].lerp(self.foot_targets[i], t)
                pos.y -= math.sin(t * math.pi) * 4.5
                self.foot_anchors[i] = pos

            self.legs[i].solve(self.pos, self.foot_anchors[i])

        aim_target = self.bobber_pos if self.bobber_pos is not None else mouse_pos
        direction = aim_target - self.pos
        dir_norm = direction.normalize() if direction.length_squared() > 1e-4 else pygame.Vector2(1, 0)

        rod_tip_goal = self.pos + dir_norm * (self.rod.total_length * 0.92)
        if self.hooked_fish is not None:
            bend = math.sin(self.bite_timer * 24.0) * 6.0
            perp = pygame.Vector2(-dir_norm.y, dir_norm.x)
            rod_tip_goal = self.pos + dir_norm * (self.rod.total_length * 0.68) + perp * bend + pygame.Vector2(0, 10)

        self.rod.solve(self.pos, rod_tip_goal)

    def draw(self, screen, debug, time_sec):
        if debug or self.bobber_pos is not None:
            pygame.draw.circle(
                screen,
                (220, 235, 255),
                (int(self.pos.x), int(self.pos.y)),
                int(self.cast_range),
                1,
            )

        for chain in self.legs:
            pts = [(int(j.x), int(j.y)) for j in chain.joints]
            pygame.draw.lines(screen, (35, 42, 54), False, pts, 4)
            pygame.draw.lines(screen, (190, 220, 240), False, pts, 2)
            for p in pts:
                pygame.draw.circle(screen, (255, 200, 80), p, 3)

        p_int = (int(self.pos.x), int(self.pos.y))
        pygame.draw.circle(screen, (52, 42, 30), p_int, self.radius + 3)
        pygame.draw.circle(screen, (235, 195, 110), p_int, self.radius + 1)
        pygame.draw.circle(screen, (205, 85, 70), p_int, self.radius - 3)

        rod_pts = [(int(j.x), int(j.y)) for j in self.rod.joints]
        pygame.draw.lines(screen, (135, 90, 48), False, rod_pts, 4)
        pygame.draw.lines(screen, (220, 175, 110), False, rod_pts, 2)
        for j in rod_pts[1:]:
            pygame.draw.circle(screen, (240, 240, 240), j, 2)

        if self.bobber_pos is not None:
            tip = rod_pts[-1]
            bobber_offset_y = math.sin(time_sec * 6.0) * 2.0
            if self.hooked_fish is not None:
                bobber_offset_y = math.sin(time_sec * 25.0) * 3.5

            bx = int(self.bobber_pos.x)
            by = int(self.bobber_pos.y + bobber_offset_y)

            ripple_r = 6 + int((time_sec * 18) % 10)
            pygame.draw.circle(screen, (180, 235, 255), (bx, int(self.bobber_pos.y)), ripple_r, 1)

            line_color = (255, 100, 100) if self.hooked_fish else (245, 245, 250)
            pygame.draw.line(screen, line_color, tip, (bx, by), 2 if self.hooked_fish else 1)

            pygame.draw.circle(screen, (240, 60, 60), (bx, by), 5)
            pygame.draw.circle(screen, (255, 255, 255), (bx, by + 2), 3)

            if self.hooked_fish is not None:
                pygame.draw.circle(screen, (255, 230, 70), (bx, by - 14), 6)


def main():
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Island Fisher — Perlin Noise + A* + FABRIK Vara & Pernas")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("consolas,monospace", 14)
    big_font = pygame.font.SysFont("segoeui,arial", 26, bold=True)

    seed = random.randint(1, 99999)
    world = World(seed)
    player = FisherPlayer((world.spawn_cell[0] + 0.5) * TILE, (world.spawn_cell[1] + 0.5) * TILE)
    fishes = []
    caught_count = 0
    total_target = 6
    debug_mode = True
    time_sec = 0.0

    def spawn_fishes(current_seed):
        nonlocal fishes, caught_count
        caught_count = 0
        rng = random.Random(current_seed)
        cells = list(world.water_cells)
        rng.shuffle(cells)
        fishes = [Fish(cells[i], is_rare=(i < 2)) for i in range(min(total_target, len(cells)))]

    def reset_world(new_seed):
        nonlocal world, player, seed
        seed = new_seed
        world = World(seed)
        player = FisherPlayer((world.spawn_cell[0] + 0.5) * TILE, (world.spawn_cell[1] + 0.5) * TILE)
        spawn_fishes(seed)

    spawn_fishes(seed)

    running = True
    while running:
        dt = clock.tick(FPS) / 1000.0
        time_sec += dt

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_g:
                    reset_world(random.randint(1, 99999))
                elif event.key == pygame.K_r:
                    reset_world(seed)
                elif event.key == pygame.K_v:
                    debug_mode = not debug_mode
                elif event.key == pygame.K_SPACE and player.hooked_fish is not None:
                    caught = player.cast_or_reel((0, 0), world)
                    if caught in fishes:
                        fishes.remove(caught)
                        caught_count += 1

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                gx, gy = event.pos[0] // TILE, event.pos[1] // TILE
                if player.hooked_fish is not None:
                    caught = player.cast_or_reel(event.pos, world)
                    if caught in fishes:
                        fishes.remove(caught)
                        caught_count += 1
                elif 0 <= gx < COLS and 0 <= gy < ROWS:
                    if world.water_swimmable[gy][gx]:
                        player.cast_or_reel(event.pos, world)
                    elif world.land_walkable[gy][gx]:
                        start_c = (int(player.pos.x // TILE), int(player.pos.y // TILE))
                        path = astar(world.land_walkable, start_c, (gx, gy))
                        if len(path) > 1:
                            player.auto_path = path[1:]

        player.update(dt, pygame.key.get_pressed(), world, pygame.mouse.get_pos())
        for fish in fishes:
            bit = fish.update(dt, world, player.bobber_pos, player.hooked_fish is not None)
            if bit:
                player.hooked_fish = fish
                player.bite_timer = 0.0

        screen.blit(world.surface, (0, 0))

        if player.auto_path:
            pts = [(int(player.pos.x), int(player.pos.y))] + [
                (int((c[0] + 0.5) * TILE), int((c[1] + 0.5) * TILE)) for c in player.auto_path
            ]
            pygame.draw.lines(screen, (255, 235, 140), False, pts, 2)

        for fish in fishes:
            fish.draw(screen, debug_mode)

        player.draw(screen, debug_mode, time_sec)

        hud_y = ROWS * TILE
        pygame.draw.rect(screen, (18, 22, 28), (0, hud_y, WIDTH, HUD_H))
        pygame.draw.line(screen, (52, 60, 74), (0, hud_y), (WIDTH, hud_y), 2)

        if player.hooked_fish is not None:
            action_tip = "FISGOU! Clique ou aperte [ESPAÇO] para capturar!"
            tip_color = (255, 220, 75)
        elif player.bobber_pos is not None:
            action_tip = "Aguardando peixe morder... (Clique na terra para recolher)"
            tip_color = (120, 225, 255)
        else:
            action_tip = "Clique na água perto da praia para lançar a vara!"
            tip_color = (215, 222, 235)

        line1 = f"Peixes Capturados: {caught_count}/{total_target}  |  {action_tip}"
        line2 = f"Seed: {world.seed}  |  [WASD/Click Terra]: Andar (A*)  |  [G]: Nova Ilha  |  [V]: Debug IK & Rotas A*"
        screen.blit(font.render(line1, True, tip_color), (12, hud_y + 10))
        screen.blit(font.render(line2, True, (150, 160, 178)), (12, hud_y + 32))

        if caught_count >= total_target:
            overlay = pygame.Surface((WIDTH, ROWS * TILE), pygame.SRCALPHA)
            overlay.fill((10, 14, 20, 165))
            screen.blit(overlay, (0, 0))
            t1 = big_font.render("TODOS OS PEIXES CAPTURADOS!", True, (95, 255, 170))
            t2 = font.render("Pressione [G] para gerar uma nova ilha ou [R] para pescar novamente.", True, (240, 240, 248))
            screen.blit(t1, (WIDTH // 2 - t1.get_width() // 2, ROWS * TILE // 2 - 26))
            screen.blit(t2, (WIDTH // 2 - t2.get_width() // 2, ROWS * TILE // 2 + 12))

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()