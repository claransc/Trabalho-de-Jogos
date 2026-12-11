"""
Sistema de Autotile por Grid Dupla (Dual Grid) — Arquitetura Orientada a Objetos.

Conceito:
- Grid Lógico (cols x rows): armazena 0 (Terreno Livre) ou 1 (Rocha/Parede).
  Toda a física e colisão do jogador ocorre exclusivamente neste grid.
- Grid Visual ((cols + 1) x (rows + 1)): deslocado em (-T/2, -T/2).
  Cada tile visual lê os 4 vizinhos lógicos ao redor e forma uma máscara de 4 bits
  (TL=1, TR=2, BL=4, BR=8) para escolher entre 16 variações de transição.

Controles:
  Clique Esquerdo : Pintar terreno selecionado
  Clique Direito  : Apagar (converter para terreno livre)
  1 / 2           : Selecionar Rocha (colisão) / Areia (livre)
  WASD / Setas    : Mover personagem
  C               : Alternar visualização da malha de colisão lógica
  D               : Alternar visualização da malha visual e máscaras (0-15)
  G               : Alternar entre mapas de exemplo
  R               : Limpar mapa
"""

import math
import random
from typing import Optional
import pygame


# --- Configurações Globais ---
TILE_SIZE = 36
HALF_TILE = TILE_SIZE // 2
GRID_COLS = 22
GRID_ROWS = 14
HUD_HEIGHT = 96
FPS = 60

TERRAIN_FREE = 0
TERRAIN_SOLID = 1

# Máscaras de bits para os 4 cantos do tile visual
BIT_TL = 1 << 0  # 1
BIT_TR = 1 << 1  # 2
BIT_BL = 1 << 2  # 4
BIT_BR = 1 << 3  # 8

# Paleta de Cores (Tema: Costa Vulcânica — Areia & Rocha)
PALETTE = {
    "bg": (22, 24, 29),
    "hud_bg": (16, 18, 22),
    "hud_border": (45, 50, 60),
    "text_main": (235, 238, 245),
    "text_muted": (145, 152, 168),
    "accent": (255, 190, 65),
    "sand_base": (226, 198, 138),
    "sand_light": (238, 214, 158),
    "sand_dark": (204, 174, 114),
    "rock_base": (68, 72, 86),
    "rock_light": (94, 100, 118),
    "rock_dark": (42, 45, 55),
    "rock_rim": (118, 126, 146),
    "player_fill": (56, 182, 255),
    "player_core": (210, 245, 255),
}


class TileRenderer:
    """Responsável por gerar (ou carregar) o atlas de 16 tiles com transições suaves."""

    def __init__(self, tile_size: int, tileset_path: Optional[str] = None):
        self.size = tile_size
        self.half = tile_size // 2
        if tileset_path:
            self.atlas = self._load_from_sheet(tileset_path)
        else:
            self.atlas = self._generate_procedural_atlas()

    def _load_from_sheet(self, path: str) -> list[pygame.Surface]:
        """Fatia uma imagem horizontal com 16 tiles (0 a 15) redimensionando se preciso."""
        sheet = pygame.image.load(path).convert_alpha()
        raw_w = sheet.get_width() // 16
        raw_h = sheet.get_height()
        tiles = []
        for idx in range(16):
            sub = sheet.subsurface((idx * raw_w, 0, raw_w, raw_h))
            tiles.append(pygame.transform.smoothscale(sub, (self.size, self.size)))
        return tiles

    def _create_sand_base(self, seed: int = 42) -> pygame.Surface:
        rng = random.Random(seed)
        surf = pygame.Surface((self.size, self.size))
        surf.fill(PALETTE["sand_base"])

        # Ondulações suaves na areia
        for _ in range(10):
            x = rng.randrange(self.size)
            y = rng.randrange(self.size)
            w = rng.randint(8, 16)
            h = rng.randint(3, 6)
            color = rng.choice([PALETTE["sand_light"], PALETTE["sand_dark"]])
            for ox in (-self.size, 0, self.size):
                pygame.draw.ellipse(surf, color, (x + ox - w // 2, y - h // 2, w, h))

        # Grãos e pequenas conchas/pedrinhas
        for _ in range(28):
            px = rng.randrange(self.size)
            py = rng.randrange(self.size)
            c = rng.choice([PALETTE["sand_light"], PALETTE["sand_dark"], (185, 155, 98)])
            surf.set_at((px, py), c)

        return surf

    def _create_rock_base(self, seed: int = 99) -> pygame.Surface:
        rng = random.Random(seed)
        surf = pygame.Surface((self.size, self.size))
        surf.fill(PALETTE["rock_base"])

        # Facetas poligonais/orgânicas de rocha
        for _ in range(18):
            cx = rng.randrange(self.size)
            cy = rng.randrange(self.size)
            rad = rng.randint(4, 9)
            tone = rng.choice([PALETTE["rock_light"], PALETTE["rock_dark"]])
            for ox in (-self.size, 0, self.size):
                for oy in (-self.size, 0, self.size):
                    pygame.draw.circle(surf, tone, (cx + ox, cy + oy), rad)

        # Textura granulada
        for _ in range(45):
            px = rng.randrange(self.size)
            py = rng.randrange(self.size)
            c = rng.choice([PALETTE["rock_rim"], PALETTE["rock_dark"]])
            surf.set_at((px, py), c)

        return surf

    def _build_masked_tile(
        self, mask: int, sand: pygame.Surface, rock: pygame.Surface
    ) -> pygame.Surface:
        """
        Constrói um tile de transição usando geometria arredondada nos cantos
        para evitar aparência excessivamente quadrada.
        """
        tile = sand.copy()
        if mask == 0:
            return tile
        if mask == 15:
            return rock.copy()

        # Máscara alfa em alta resolução (2x) para anti-aliasing natural
        scale = 2
        s2 = self.size * scale
        h2 = self.half * scale
        r_outer = int(h2 * 0.92)

        alpha_mask = pygame.Surface((s2, s2), pygame.SRCALPHA)
        corners = [
            (BIT_TL, 0, 0, 0, 0),
            (BIT_TR, h2, 0, h2, 0),
            (BIT_BL, 0, h2, 0, h2),
            (BIT_BR, h2, h2, h2, h2),
        ]

        # Preenche os quadrantes sólidos com cantos externos arredondados
        for bit, qx, qy, cx, cy in corners:
            if mask & bit:
                # Centro do círculo deslocado para criar curva suave no canto livre
                center_x = h2 if cx == 0 else h2
                center_y = h2 if cy == 0 else h2
                pygame.draw.circle(alpha_mask, (255, 255, 255, 255), (center_x, center_y), r_outer)
                # Preenche as conexões ortogonais caso o vizinho adjacente também seja sólido
                horiz_nb = bit ^ BIT_TR if bit in (BIT_TL, BIT_TR) else bit ^ BIT_BR
                vert_nb = bit ^ BIT_BL if bit in (BIT_TL, BIT_BL) else bit ^ BIT_BR
                if mask & horiz_nb:
                    pygame.draw.rect(alpha_mask, (255, 255, 255, 255), (qx, qy + (h2 - r_outer if qy == 0 else 0), h2, r_outer))
                if mask & vert_nb:
                    pygame.draw.rect(alpha_mask, (255, 255, 255, 255), (qx + (h2 - r_outer if qx == 0 else 0), qy, r_outer, h2))
                # Preenche o miolo se ambos os adjacentes forem sólidos
                if (mask & horiz_nb) and (mask & vert_nb):
                    pygame.draw.rect(alpha_mask, (255, 255, 255, 255), (qx, qy, h2, h2))

        # Reduz para o tamanho final suavizando as bordas
        smooth_alpha = pygame.transform.smoothscale(alpha_mask, (self.size, self.size))

        # Cria camada da rocha recortada pela máscara
        rock_layer = rock.copy().convert_alpha()
        rock_layer.blit(smooth_alpha, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

        # Gera sombra projetada na areia e borda iluminada na rocha
        shadow_layer = pygame.Surface((self.size, self.size), pygame.SRCALPHA)
        rim_layer = pygame.Surface((self.size, self.size), pygame.SRCALPHA)

        for y in range(self.size):
            for x in range(self.size):
                a = smooth_alpha.get_at((x, y)).a
                if a > 120:
                    # Verifica vizinho acima para luz de topo
                    if y > 0 and smooth_alpha.get_at((x, y - 1)).a <= 120:
                        rim_layer.set_at((x, y), (*PALETTE["rock_rim"], 210))
                    # Verifica vizinho abaixo para sombra na areia
                    for dy in range(1, 4):
                        if y + dy < self.size and smooth_alpha.get_at((x, y + dy)).a <= 120:
                            alpha_sh = 95 - (dy * 25)
                            shadow_layer.set_at((x, y + dy), (35, 28, 18, max(0, alpha_sh)))

        tile.blit(shadow_layer, (0, 0))
        tile.blit(rock_layer, (0, 0))
        tile.blit(rim_layer, (0, 0))
        return tile

    def _generate_procedural_atlas(self) -> list[pygame.Surface]:
        sand = self._create_sand_base()
        rock = self._create_rock_base()
        return [self._build_masked_tile(mask, sand, rock) for mask in range(16)]


class TileMap:
    """Gerencia o grid lógico, cache de renderização e colisões AABB."""

    def __init__(self, cols: int, rows: int, tile_size: int, renderer: TileRenderer):
        self.cols = cols
        self.rows = rows
        self.tile_size = tile_size
        self.half = tile_size // 2
        self.renderer = renderer

        self.grid = [[TERRAIN_FREE] * cols for _ in range(rows)]
        self._dirty = True
        self._cached_surface = pygame.Surface((cols * tile_size, rows * tile_size))
        self.preset_index = 0
        self.load_preset(0)

    def clear(self):
        self.grid = [[TERRAIN_FREE] * self.cols for _ in range(self.rows)]
        self._dirty = True

    def load_preset(self, index: int):
        """Carrega cenários demonstrativos para testar todas as 16 combinações."""
        self.preset_index = index % 3
        self.clear()

        # Bordas externas sólidas
        for x in range(self.cols):
            self.grid[0][x] = TERRAIN_SOLID
            self.grid[self.rows - 1][x] = TERRAIN_SOLID
        for y in range(self.rows):
            self.grid[y][0] = TERRAIN_SOLID
            self.grid[y][self.cols - 1] = TERRAIN_SOLID

        if self.preset_index == 0:
            # Cenário 1: Ilhas e pontes diagonais (testa máscaras 6 e 9)
            blocks = [(5, 3, 4, 3), (13, 7, 5, 4), (4, 9, 3, 2)]
            for bx, by, bw, bh in blocks:
                for y in range(by, by + bh):
                    for x in range(bx, bx + bw):
                        self.grid[y][x] = TERRAIN_SOLID
            # Conexão diagonal proposital para evidenciar o Dual Grid
            self.grid[6][9] = TERRAIN_SOLID
            self.grid[7][10] = TERRAIN_SOLID
            self.grid[4][15] = TERRAIN_SOLID

        elif self.preset_index == 1:
            # Cenário 2: Corredores e pilares
            for x in range(3, self.cols - 3, 4):
                for y in range(3, self.rows - 3, 3):
                    self.grid[y][x] = TERRAIN_SOLID
                    if x + 1 < self.cols - 2:
                        self.grid[y][x + 1] = TERRAIN_SOLID

        else:
            # Cenário 3: Arena central com obstáculos
            cx, cy = self.cols // 2, self.rows // 2
            for dy in range(-2, 3):
                for dx in range(-3, 4):
                    if abs(dx) == 3 or abs(dy) == 2:
                        if not (dx == 0 or dy == 0):
                            self.grid[cy + dy][cx + dx] = TERRAIN_SOLID

        self._dirty = True

    def set_cell(self, gx: int, gy: int, value: int):
        if 0 <= gx < self.cols and 0 <= gy < self.rows:
            if self.grid[gy][gx] != value:
                self.grid[gy][gx] = value
                self._dirty = True

    def get_cell(self, gx: int, gy: int) -> int:
        if 0 <= gx < self.cols and 0 <= gy < self.rows:
            return self.grid[gy][gx]
        return TERRAIN_FREE

    def compute_dual_mask(self, vx: int, vy: int) -> int:
        """Calcula a máscara de 4 bits para o vértice visual (vx, vy)."""
        tl = self.get_cell(vx - 1, vy - 1) * BIT_TL
        tr = self.get_cell(vx, vy - 1) * BIT_TR
        bl = self.get_cell(vx - 1, vy) * BIT_BL
        br = self.get_cell(vx, vy) * BIT_BR
        return tl | tr | bl | br

    def is_rect_colliding(self, rect: pygame.Rect) -> bool:
        """Verifica colisão exclusivamente contra o grid lógico."""
        left = rect.left // self.tile_size
        right = (rect.right - 1) // self.tile_size
        top = rect.top // self.tile_size
        bottom = (rect.bottom - 1) // self.tile_size

        for gy in range(top, bottom + 1):
            for gx in range(left, right + 1):
                if not (0 <= gx < self.cols and 0 <= gy < self.rows):
                    return True
                if self.grid[gy][gx] == TERRAIN_SOLID:
                    return True
        return False

    def _rebuild_cache(self):
        self._cached_surface.fill(PALETTE["bg"])
        for vy in range(self.rows + 1):
            for vx in range(self.cols + 1):
                mask = self.compute_dual_mask(vx, vy)
                px = vx * self.tile_size - self.half
                py = vy * self.tile_size - self.half
                self._cached_surface.blit(self.renderer.atlas[mask], (px, py))
        self._dirty = False

    def draw(self, target: pygame.Surface):
        if self._dirty:
            self._rebuild_cache()
        target.blit(self._cached_surface, (0, 0))


class Player:
    """Personagem controlável com normalização diagonal e deslizamento em quinas."""

    def __init__(self, x: int, y: int, size: int = 20):
        self.rect = pygame.Rect(x, y, size, size)
        self.speed = 3.5
        self._fx = float(x)
        self._fy = float(y)

    def reset_position(self, x: int, y: int):
        self._fx = float(x)
        self._fy = float(y)
        self.rect.topleft = (x, y)

    def update(self, keys: pygame.key.ScancodeWrapper, tilemap: TileMap):
        dx = (keys[pygame.K_RIGHT] or keys[pygame.K_d]) - (keys[pygame.K_LEFT] or keys[pygame.K_a])
        dy = (keys[pygame.K_DOWN] or keys[pygame.K_s]) - (keys[pygame.K_UP] or keys[pygame.K_w])

        if dx == 0 and dy == 0:
            return

        # Normaliza velocidade diagonal
        length = math.hypot(dx, dy)
        vx = (dx / length) * self.speed
        vy = (dy / length) * self.speed

        # Movimento horizontal
        self._fx += vx
        self.rect.x = round(self._fx)
        if tilemap.is_rect_colliding(self.rect):
            self._fx -= vx
            self.rect.x = round(self._fx)

        # Movimento vertical
        self._fy += vy
        self.rect.y = round(self._fy)
        if tilemap.is_rect_colliding(self.rect):
            self._fy -= vy
            self.rect.y = round(self._fy)

    def draw(self, target: pygame.Surface):
        # Sombra sob o jogador
        shadow_rect = self.rect.move(0, 3)
        pygame.draw.ellipse(target, (20, 22, 28), shadow_rect)
        # Corpo
        pygame.draw.rect(target, PALETTE["player_fill"], self.rect, border_radius=5)
        inner = self.rect.inflate(-8, -8)
        pygame.draw.rect(target, PALETTE["player_core"], inner, border_radius=3)
        pygame.draw.rect(target, (255, 255, 255), self.rect, 2, border_radius=5)


class Game:
    """Controlador principal da aplicação e interface."""

    def __init__(self):
        pygame.init()
        self.width = GRID_COLS * TILE_SIZE
        self.height = GRID_ROWS * TILE_SIZE + HUD_HEIGHT
        self.screen = pygame.display.set_mode((self.width, self.height))
        pygame.display.set_caption("Dual Grid Autotile — Rocha & Areia")
        self.clock = pygame.time.Clock()

        self.font_sm = pygame.font.SysFont("consolas,dejavusansmono,monospace", 13)
        self.font_md = pygame.font.SysFont("segoeui,arial,sans-serif", 15, bold=True)

        self.renderer = TileRenderer(TILE_SIZE)
        self.tilemap = TileMap(GRID_COLS, GRID_ROWS, TILE_SIZE, self.renderer)
        self.player = Player(TILE_SIZE + 8, TILE_SIZE + 8)

        self.brush = TERRAIN_SOLID
        self.show_collision = False
        self.show_debug = False
        self.running = True

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.running = False
                elif event.key == pygame.K_1:
                    self.brush = TERRAIN_SOLID
                elif event.key == pygame.K_2:
                    self.brush = TERRAIN_FREE
                elif event.key == pygame.K_c:
                    self.show_collision = not self.show_collision
                elif event.key == pygame.K_d:
                    self.show_debug = not self.show_debug
                elif event.key == pygame.K_r:
                    self.tilemap.clear()
                elif event.key == pygame.K_g:
                    self.tilemap.load_preset(self.tilemap.preset_index + 1)
                    self.player.reset_position(TILE_SIZE + 8, TILE_SIZE + 8)

    def handle_painting(self):
        buttons = pygame.mouse.get_pressed()
        if not (buttons[0] or buttons[2]):
            return

        mx, my = pygame.mouse.get_pos()
        gx, gy = mx // TILE_SIZE, my // TILE_SIZE
        if 0 <= gx < GRID_COLS and 0 <= gy < GRID_ROWS:
            target_val = self.brush if buttons[0] else TERRAIN_FREE
            # Evita prender o jogador ao pintar em cima dele
            cell_rect = pygame.Rect(gx * TILE_SIZE, gy * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            if target_val == TERRAIN_SOLID and cell_rect.colliderect(self.player.rect):
                return
            self.tilemap.set_cell(gx, gy, target_val)

    def draw_overlays(self):
        # Sobreposição da malha de colisão lógica (Tecla C)
        if self.show_collision:
            col_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
            col_surf.fill((235, 64, 52, 95))
            for y in range(GRID_ROWS):
                for x in range(GRID_COLS):
                    if self.tilemap.grid[y][x] == TERRAIN_SOLID:
                        self.screen.blit(col_surf, (x * TILE_SIZE, y * TILE_SIZE))
            for x in range(GRID_COLS + 1):
                pygame.draw.line(self.screen, (255, 255, 255, 40), (x * TILE_SIZE, 0), (x * TILE_SIZE, GRID_ROWS * TILE_SIZE))
            for y in range(GRID_ROWS + 1):
                pygame.draw.line(self.screen, (255, 255, 255, 40), (0, y * TILE_SIZE), (self.width, y * TILE_SIZE))

        # Sobreposição da malha visual deslocada e máscaras de bits (Tecla D)
        if self.show_debug:
            for vx in range(GRID_COLS + 1):
                px = vx * TILE_SIZE - HALF_TILE
                pygame.draw.line(self.screen, (255, 210, 60), (px, 0), (px, GRID_ROWS * TILE_SIZE), 1)
            for vy in range(GRID_ROWS + 1):
                py = vy * TILE_SIZE - HALF_TILE
                pygame.draw.line(self.screen, (255, 210, 60), (0, py), (self.width, py), 1)

            for vy in range(GRID_ROWS + 1):
                for vx in range(GRID_COLS + 1):
                    mask = self.tilemap.compute_dual_mask(vx, vy)
                    lbl = self.font_sm.render(str(mask), True, (255, 230, 100), (15, 15, 20))
                    cx = vx * TILE_SIZE - lbl.get_width() // 2
                    cy = vy * TILE_SIZE - lbl.get_height() // 2
                    self.screen.blit(lbl, (cx, cy))

        # Cursor de seleção no grid lógico
        mx, my = pygame.mouse.get_pos()
        gx, gy = mx // TILE_SIZE, my // TILE_SIZE
        if 0 <= gx < GRID_COLS and 0 <= gy < GRID_ROWS:
            cursor_color = PALETTE["accent"] if self.brush == TERRAIN_SOLID else PALETTE["player_fill"]
            pygame.draw.rect(
                self.screen,
                cursor_color,
                (gx * TILE_SIZE, gy * TILE_SIZE, TILE_SIZE, TILE_SIZE),
                2,
                border_radius=3,
            )

    def draw_hud(self):
        y0 = GRID_ROWS * TILE_SIZE
        pygame.draw.rect(self.screen, PALETTE["hud_bg"], (0, y0, self.width, HUD_HEIGHT))
        pygame.draw.line(self.screen, PALETTE["hud_border"], (0, y0), (self.width, y0), 2)

        # Miniaturas do Atlas (16 estados da máscara)
        thumb_size = 28
        spacing = (self.width - 24) // 16
        for mask in range(16):
            tx = 12 + mask * spacing + (spacing - thumb_size) // 2
            ty = y0 + 10
            thumb = pygame.transform.smoothscale(self.renderer.atlas[mask], (thumb_size, thumb_size))
            self.screen.blit(thumb, (tx, ty))
            pygame.draw.rect(self.screen, PALETTE["hud_border"], (tx, ty, thumb_size, thumb_size), 1)

            num = self.font_sm.render(f"{mask:02d}", True, PALETTE["text_muted"])
            self.screen.blit(num, (tx + thumb_size // 2 - num.get_width() // 2, ty + thumb_size + 3))

        # Barra de status e atalhos
        mode_label = "ROCHA [Colisão]" if self.brush == TERRAIN_SOLID else "AREIA [Livre]"
        mode_color = PALETTE["accent"] if self.brush == TERRAIN_SOLID else PALETTE["player_fill"]

        status_surf = self.font_md.render(f"Pincel: {mode_label}", True, mode_color)
        self.screen.blit(status_surf, (14, y0 + 64))

        help_text = "1/2: Material  |  Click Esq/Dir: Pintar/Apagar  |  C: Colisão  |  D: Máscaras  |  G: Mapa  |  R: Limpar"
        help_surf = self.font_sm.render(help_text, True, PALETTE["text_muted"])
        self.screen.blit(help_surf, (self.width - help_surf.get_width() - 14, y0 + 67))

    def run(self):
        while self.running:
            self.handle_events()
            self.handle_painting()
            self.player.update(pygame.key.get_pressed(), self.tilemap)

            self.tilemap.draw(self.screen)
            self.draw_overlays()
            self.player.draw(self.screen)
            self.draw_hud()

            pygame.display.flip()
            self.clock.tick(FPS)

        pygame.quit()


if __name__ == "__main__":
    Game().run()