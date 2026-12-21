/* gridroute.c - two-layer grid maze router used by pcbgen.py
 *
 * route_net() connects the pad groups of one net.  The caller supplies, for
 * this net only, where a track centre may go on each layer (free_t), where a
 * via may go (free_v) and which cells belong to which pad (group, -1 none).
 * Group 0 starts the tree; each pass runs A* from the whole tree to the
 * nearest unconnected group, then adds the path and that group to the tree.
 *
 * States are (layer, y, x, heading) so bends can be penalised, which keeps
 * the tracks straight.  Moves: 8 neighbours on a layer, or a via.
 *
 * Cells with pen set are usable at an extra cost (pen_cost per step, four
 * times that for a via): the rip-up pass uses this to find the path that
 * crosses the fewest existing tracks.
 *
 * Output (ints): for each connection  n, then n triples layer,x,y.
 * Returns the number of ints written, or -(groups left) on failure.
 *
 * Build: cc -O3 -shared -fPIC -o gridroute.so gridroute.c -lm
 */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

static const int DX[8] = {1, 1, 0, -1, -1, -1, 0, 1};
static const int DY[8] = {0, 1, 1, 1, 0, -1, -1, -1};

typedef struct { float f; int s; } item;

static item *heap;
static int hn, hcap;

static void push(float f, int s)
{
    if (hn == hcap) {
        hcap = hcap ? hcap * 2 : 1 << 16;
        heap = realloc(heap, sizeof(item) * hcap);
    }
    int i = hn++;
    while (i) {
        int p = (i - 1) / 2;
        if (heap[p].f <= f) break;
        heap[i] = heap[p];
        i = p;
    }
    heap[i].f = f;
    heap[i].s = s;
}

static item pop(void)
{
    item top = heap[0], last = heap[--hn];
    int i = 0;
    for (;;) {
        int c = 2 * i + 1;
        if (c >= hn) break;
        if (c + 1 < hn && heap[c + 1].f < heap[c].f) c++;
        if (heap[c].f >= last.f) break;
        heap[i] = heap[c];
        i = c;
    }
    heap[i] = last;
    return top;
}

int route_net(int W, int H, const uint8_t *free_t, const uint8_t *free_v,
              const int16_t *group, int ngroups,
              const float *gx, const float *gy, const float *gr,
              const uint8_t *pen, const uint8_t *penv, float pen_cost,
              float via_cost, float bend_cost, int *out, int outmax)
{
    const int cells = W * H, NS = 2 * cells * 9;      /* heading 8 = none */
    float *dist = malloc(sizeof(float) * NS);
    int *prev = malloc(sizeof(int) * NS);
    uint8_t *tree = calloc(2 * cells, 1);
    uint8_t *done = calloc(ngroups, 1);
    int left = ngroups - 1, nout = 0;

    done[0] = 1;
    for (int i = 0; i < 2 * cells; i++)
        if (group[i] == 0) tree[i] = 1;

    float *hmap = malloc(sizeof(float) * cells);
    while (left > 0) {
        for (int i = 0; i < NS; i++) dist[i] = INFINITY;
        for (int c = 0; c < cells; c++) {
            int x = c % W, y = c / W;
            float h = 1e30f;
            for (int g = 0; g < ngroups; g++)
                if (!done[g]) {
                    float e = hypotf(x - gx[g], y - gy[g]) - gr[g];
                    if (e < h) h = e;
                }
            hmap[c] = h < 0 ? 0 : h;
        }
        hn = 0;
        for (int i = 0; i < 2 * cells; i++)
            if (tree[i]) {
                int s = i * 9 + 8;
                dist[s] = 0;
                prev[s] = -1;
                push(0, s);
            }
        int goal = -1;
        while (hn) {
            item it = pop();
            int s = it.s, c = s / 9, hd = s % 9;
            int l = c / cells, y = (c % cells) / W, x = c % W;
            float d = dist[s];
            float h = hmap[c % cells];
            if (it.f > d + h + 1e-3f) continue;           /* stale entry */
            if (group[c] > 0 && !done[group[c]]) { goal = s; break; }
            for (int k = 0; k < 8; k++) {
                int nx = x + DX[k], ny = y + DY[k];
                if (nx < 0 || ny < 0 || nx >= W || ny >= H) continue;
                int nc = l * cells + ny * W + nx;
                if (!free_t[nc] && group[nc] < 0) continue;
                /* a group cell of another (unwanted) net never appears: the
                   caller passes only this net's pads */
                float step = (k & 1) ? 1.41421356f : 1.0f;
                if (hd != 8 && hd != k) {
                    int turn = abs(hd - k);
                    if (turn > 4) turn = 8 - turn;
                    step += bend_cost * turn;
                }
                step += pen_cost * pen[nc];
                int ns = nc * 9 + k;
                float nd = d + step;
                if (nd < dist[ns]) {
                    dist[ns] = nd;
                    prev[ns] = s;
                    push(nd + hmap[ny * W + nx], ns);
                }
            }
            if (free_v[c % cells]) {
                int nc = (1 - l) * cells + c % cells;
                if (free_t[nc] || group[nc] >= 0) {
                    int ns = nc * 9 + 8;
                    float nd = d + via_cost + pen_cost * 4 * penv[c % cells];
                    if (nd < dist[ns]) {
                        dist[ns] = nd;
                        prev[ns] = s;
                        push(nd + h, ns);
                    }
                }
            }
        }
        if (goal < 0) break;

        /* walk back, write the path, grow the tree */
        int n = 0;
        for (int s = goal; s >= 0; s = prev[s]) n++;
        if (nout + 1 + 3 * n > outmax) break;
        out[nout++] = n;
        int base = nout;
        nout += 3 * n;
        int i = n - 1;
        for (int s = goal; s >= 0; s = prev[s], i--) {
            int c = s / 9;
            out[base + 3 * i] = c / cells;
            out[base + 3 * i + 1] = c % W;
            out[base + 3 * i + 2] = (c % cells) / W;
            tree[c] = 1;
        }
        int g = group[goal / 9];
        done[g] = 1;
        left--;
        for (int j = 0; j < 2 * cells; j++)
            if (group[j] == g) tree[j] = 1;
    }
    free(hmap); free(dist); free(prev); free(tree); free(done);
    return left ? -left : nout;
}
