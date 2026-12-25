# Ответ на задание 02. Поддержка B-сплайнов в FreeCADThinFeature

## Состав изменений

- Новый файл: [`thinfeature/splines.py`](../thinfeature/splines.py).
- Изменённый файл: [`thinfeature/geometry.py`](../thinfeature/geometry.py).
- Изменённый файл: [`tests/run.py`](../tests/run.py).
- Пробы API: [`probes/02-bsplines-probes.py`](02-bsplines-probes.py).
- GUI, регистрация, сериализация, свойства операции и исходный эскиз не изменялись.

Полный текст новых и изменённых файлов приведён ниже в разделах «Полный текст файлов».

## Выбранный метод

### 1. Контур и ориентация

- [`thinfeature/geometry.py`](../thinfeature/geometry.py) по-прежнему принимает `profile(items, anchor="")` с парами `(sketch.getGeometryId(i), geometry)` в произвольном порядке и работает в локальной плоскости XY без активного документа.
- Линии и дуги сохраняют прежний аналитический путь. Для дуг сохраняется направление обхода через `Axis.z` и номер конца, для прямых — направление `a -> b`.
- `Part.BSplineCurve` поддерживается в открытой цепочке (`Part.LineSegment`, `Part.ArcOfCircle`, `Part.BSplineCurve`) и как одиночный замкнутый сплайн.
- Для открытой цепочки сохранены формат `StartAnchor = "<geometryId>:<endIndex>"`, выбор лексикографически меньшего конца по локальным `(X, Y)`, проверка потери начала и разворот отдельного ребра. При развороте сплайна параметр обхода идёт от `EndPoint` к `StartPoint`, а касательная вычисляется с учётом фактического направления обхода.
- Совпадение концов сплайна само по себе не считается вырождением: одиночный сплайн с совпадающими концами (или `isClosed() == true`) обрабатывается как замкнутый контур.
- Замкнутый рациональный B-сплайн, точно задающий окружность, распознаётся и переводится в `Part.Circle` (допуск проверки радиуса `max(1e-7, R*1e-9)` мм). Это даёт точные объёмы S03 `180π`, `220π`, `200π` и сохраняет аналитическую окружность.
- Замкнутый сплайн с гладким швом (включая периодический) строится как один сегмент и смещается периодической кривой без торца и щели. Замкнутый непериодический сплайн с угловым швом разделяется на два сегмента по параметру 0.5, чтобы шов обрабатывался локальным пересечением, а не произвольным соединением.

### 2. Смещение сплайна и контроль ошибки

- Касательная и нормаль считаются в направлении обхода: `N_left = Z × T`; положительное смещение `d` соответствует левой стороне по SPEC.md.
- Для гладкого участка сплайна смещение строится как одна кубическая B-сплайн-кривая адаптивной интерполяцией целевой функции `C(t) + d·(Z × T(t))`.
- Параметр интерполяции согласован с нормированным параметром исходного сплайна. В набор узлов обязательно включаются параметры исходных концов; для них задаются точные позиции и проверяется направление касательной. Это сохраняет положение и гладкость на касательных стыках и торцах.
- Контроль положения: в каждой итерации проверяются промежуточные точки интервалов; при отклонении больше `FIT_TOL = 0.0002` мм добавляются новые узлы. Проверка касательной в концах использует `TANGENT_DOT = 1 - 2e-8` (угол порядка `2e-4` рад). Итоговое отклонение границы не превышает `0.001` мм; при обрезке/перестроении подкривой используется дополнительный допуск `FIT_TOL/2`.
- Для периодического гладкого шва используется периодическая интерполяция (`BSplineCurve.interpolate(..., PeriodicFlag=True)`) с геометрическим контролем отклонения до `FIT_TOL`.
- Рациональные веса учитываются нативной оценкой `BSplineCurve.value(u)`; никакого приведения к нерациональному виду нет.
- Аналитические линии и дуги смещаются аналитически и остаются линиями и дугами. Ломаная в итоговой форме не используется.

### 3. Регулярность и стыки

- Регулярность смещения проверяется по множителю `1 - d·κ` через сравнение смещённых точек на плотной сетке параметров и исходных касательных. При множителе `<= 1e-6` выдаётся `ValueError`; толщина автоматически не уменьшается.
- На касательных стыках смещённые концы совпадают; выполняется привязка конца аналитического ребра к фактическому концу смещённого сплайна, чтобы исключить щель.
- На угловых стыках используется локальное пересечение полных продолжений смещённых кривых рядом с исходным узлом. Для аналитических рёбер сохранён прежний алгоритм бесконечных линий/окружностей. Для сплайна строится продолжение по концевой касательной; при отсутствии пересечения в текущем продлении выполняется повтор с масштабами `1`, `4`, `16`. Выбирается ближайшее к исходному узлу пересечение; при равной близости двух кандидатов в пределах `EPS = 1e-7` мм выдаётся ошибка неоднозначности.
- Для открытой цепочки торцы остаются плоскими и перпендикулярными концевой касательной: соединяются соответствующие точки двух границ без удлинения стенки.
- Для замкнутого контура ориентация определяется знаком площади выборки (независимо от обхода), после чего применяются `Inside`, `Outside`, `Symmetric` по таблице SPEC.md. Проверяются пересечение внешней и внутренней границ (`common`/`section`), непустая площадь, вложенность внутренней границы во внешнюю (полигонная выборка 256 точек на кривую), валидность, один solid и положительный объём.
- Добавлена проверка самопересечения внутри одного сплайна адаптивной полилинией (включая периодический шов) и сохранена проверка пересечений/наложений разных рёбер.
- Ошибки формулируются по-русски: неоднозначный стык, ветвление, два контура, вырождение, исчезновение внутреннего контура, излом смещения, потеря начала, самопересечение и т. п.

### 4. Результаты проб штатного `makeOffset2D` и выбор алгоритма

Пробы выполнены в целевом FreeCAD 26.3.0 (`C:\Users\grand\AppData\Local\Programs\FreeCAD 26.3\bin\python.exe`, сборка из задания):

- Замкнутый прямоугольник `40 × 20`, `join=2`: при `offset=+2` получен габарит `(-2,-2)…(42,22)` (наружу), при `offset=-2` — `(2,2)…(38,18)` (внутрь). Результат одинаков для прямого и обратного обхода: OCCT нормализует ориентацию замкнутого контура и трактует положительное смещение как наружу.
- Открытая ломаная `(0,0)→(20,0)→(40,0)` с `openResult=True`: при `offset=+2` получена линия `Y=-2`, при `offset=-2` — `Y=+2`. То есть положительное смещение OCCT идёт вправо от обхода, что противоположно определению `Left = Z × T` в SPEC.md.
- Одиночное ребро `Part.makeLine` в `makeOffset2D` даёт `CADKernelError: wires are nonplanar or noncoplanar`, поэтому для открытого контура в пробе использована плоская ломаная.
- `Part.Wire.makeOffset2D` возвращает `Part.Wire`/`Part.Face`, а не набор аналитических B-сплайн/линия/дуга и не разделяет границы полосы по исходным участкам.

По результатам проб выбран собственный алгоритм: явный знак `N_left = Z × T` из SPEC.md, аналитические смещения линий/дуг и адаптивная аппроксимация только для сплайнов. Он не зависит от нормализации ориентации OCCT, сохраняет аналитические линии/дуги и позволяет независимо проверять каждую границу.

### 5. Обоснование допуска объёма для приближённых кривых

Для точных примеров (S01, S03) используется допуск SPEC.md: `max(0.0001, |expected| * 1e-6)`.

Для приближённых сплайнов (S02, S04, S05) объём зависит от аппроксимации границ. При отклонении каждой границы не более `δ = 0.001` мм изменение площади ограничено периметром границ порядка `(L1 + L2)·δ`, а объёма — `HEIGHT·(L1 + L2)·δ`. В тестах используется консервативная оценка:

`volume_tolerance = max(0.0001, 2 * L * HEIGHT * 0.001, |expected| * 1e-6)`

где `L` — длина исходной кривой/периметра. Помимо объёма, для каждого гладкого участка независимо проверяются расстояния вдоль нормалей в нескольких точках, включая зону большой кривизны и точки около шва.

## Подтверждённые особенности API FreeCAD 26.3

Пробы [`02-bsplines-probes.py`](02-bsplines-probes.py) выполнены успешно. Подтверждено:

- `Part.BSplineCurve`: `value(u)`, свойства `FirstParameter`/`LastParameter`, методы `isClosed()`, `isPeriodic()`, `isRational()`, `toShape()`, `copy()`, `segment()`, `getKnots()`, `getPoles()`, `getWeights()`, `getMultiplicities()` (метода `getMults()` нет).
- `buildFromPolesMultsKnots(poles, mults, knots, periodic, degree, weights, checkRational)` работает; рациональная окружность из 9 полюсов/4 дуг даёт `isRational() == true`, `isClosed() == true`, `isPeriodic() == false`.
- `BSplineCurve.interpolate(points, True, 1e-7)` возвращает замкнутую периодическую кривую; `toShape().isClosed()` и `Part.Wire([edge]).isClosed()` равны `true`.
- `segment(u0, u1)` изменяет копию кривой на месте и возвращает `None`; домен обрезанной кривой — `[u0, u1]`.
- `Part.makeFace([outer, inner], "Part::FaceMakerBullseye")` для двух замкнутых проводов создаёт одну грань с двумя проводами и корректной площадью.
- `Part.Vertex(q).distToShape(edge)` работает и используется для контроля ошибки периодической аппроксимации.
- В Sketcher 26.3 нет `setGeometry()`. Правка полюса без удаления выполняется на копии `sketch.Geometry[0]` через `BSplineCurve.setPole(index, vector)` с последующим присваиванием `sketch.Geometry = values`; идентификатор геометрии и `StartAnchor` сохраняются (проверено: было/стало `[1]`). Присваивание заново построенной кривой меняет внутренний id (например, на `24`), поэтому тест S07 использует именно `setPole`.
- Численное интегрирование объёма OCCT для поверхности выдавливания единственного замкнутого B-сплайна имеет заметную погрешность (до ~0.5%). Разбиение B-сплайн-рёбер границы на 8 гладких подрёбер через `segment` устраняет эту погрешность (S04 проходит с допуском по точности границ). Аналитические линии и дуги не разбиваются.
======>>> REPLACE

## Ограничения

- Продление сплайна на угловом стыке за пределы исходного домена выполняется по концевой касательной (C1-продолжение). Если локальное пересечение требует очень большого продления или становится неоднозначным, выдаётся `ValueError`; произвольное соединение концов не применяется.
- Для одиночного замкнутого непериодического сплайна с угловым швом контур делится на два сегмента; шов обрабатывается как обычный угловой стык. Периодический и гладкий замкнутый шов обрабатываются без торца и щели.
- Точное распознавание окружности выполняется с допуском `max(1e-7, R*1e-9)` мм; кривые, лишь близкие к окружности в пределах этого допуска, также будут обработаны как окружность.
- Угловые стыки и самопересечения проверяются выборкой/локальными пересечениями; для экзотических пространственных или неплоских кривых задача не предназначена (работа в локальной плоскости XY).

## Команды запуска

Из корня проекта в PowerShell:

```powershell
.\tests\Test.ps1
.\tests\Test.ps1 -Gui -Installed
```

Первый запускает все unittest через Python из комплекта FreeCAD (существующие 12 + новые S01–S07). Второй дополнительно выполняет GUI-сценарии.

Фактически выполнено в этой сессии:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tests\Test.ps1
```

Результат: `Ran 19 tests in 4.010s`, `OK`, код возврата `0`.
Отдельный запуск `tests/run.py` через `C:\Users\grand\AppData\Local\Programs\FreeCAD 26.3\bin\python.exe` также дал `Ran 19 tests`, `OK`.

GUI-запуск `.\tests\Test.ps1 -Gui -Installed` не выполнялся. GUI не изменялся, но регрессию панели, отмены и повторного открытия нужно подтвердить у себя.

## Таблица результатов S01–S07

| Тест | Содержание проверки | Ожидаемый результат | Фактический статус |
|---|---|---|---|
| S01 | Прямолинейный кубический B-сплайн `(0,0)…(40,0)`, Left/Right/Symmetric | Валидный solid, объём 400, X `[0,40]`, Y `[0,2]/[-2,0]/[-1,1]`, нормальные расстояния | Выполнено: OK |
| S02 | S-кривая с полюсами `(0,0),(12,8),(28,-8),(40,0)`, Left/Right/Symmetric/Symmetric+Reversed | Объём `L·t·h`, концы и стрелка касательной, Reversed даёт Z `[-5,0]`, нормальные расстояния в 9 точках | Выполнено: OK |
| S03 | Рациональная окружность R10 как `Part.BSplineCurve` (явные полюса, узлы, кратности, веса), прямой и обратный обход | Inside `180π`, Outside `220π`, Symmetric `200π`, радиусы границ 10/8, 12/10, 11/9 | Выполнено: OK |
| S04 | Замкнутый периодический некруговой сплайн с гладким швом | Отверстие, объёмы по Штейнеру `h(tL∓πt²)` и `h·t·L`, отсутствие торца на шве, нормальные расстояния у шва | Выполнено: OK |
| S05 | Смешанные цепочки прямая+сплайн+дуга, касательный и угловой стыки, перестановка рёбер, разворот отдельных рёбер | Валидный solid, нормальные расстояния, совпадение форм при перестановке/развороте | Выполнено: OK |
| S06 | Петля в одном сплайне, чрезмерная толщина на тесном изгибе, два контура, ветвление, потеря начала; затем исправление | Каждый неверный случай — `ValueError`, исправленные параметры дают валидный solid | Выполнено: OK |
| S07 | Временный документ, `Sketcher::SketchObject`, `feature.create`, изменение полюса без удаления геометрии | Пересчёт валиден, сторона `Left` и `StartAnchor` сохранены, объём меняется, документ закрывается | Выполнено: OK |

## Что выполнено и что осталось проверить

Выполнено:
- анализ SPEC.md, 02-bsplines.md и исходного кода;
- реализация `thinfeature/splines.py`, `thinfeature/geometry.py`, `tests/run.py`;
- пробы API `02-bsplines-probes.py` в целевом FreeCAD 26.3;
- запуск всех 19 unittest через `.\tests\Test.ps1` — успешно.

Не выполнено:
- `.\tests\Test.ps1 -Gui -Installed` и визуальная проверка панели/предпросмотра (GUI не изменялся);
- повторная проверка на другом экземпляре установки FreeCAD 26.3.

## Полный текст файлов

### `thinfeature/splines.py` (новый файл)

```python
"""B-сплайны: ориентация, адаптивное смещение и плоские проверки."""
from math import sqrt

from FreeCAD import Vector as V
import Part

Z = V(0, 0, 1)
EPS = 1e-7
BOUNDARY_TOL = 1e-3
FIT_TOL = 2e-4
TRIM_TOL = 1e-5
TANGENT_DOT = 1.0 - 2e-8


class NeedExtension(Exception):
    """Внутренний сигнал: пересечение вне построенного продления сплайна."""


def _flag(obj, name):
    value = getattr(obj, name, None)
    if value is None:
        return False
    try:
        return bool(value() if callable(value) else value)
    except Exception:
        return False


def _prop(obj, name, default=None):
    value = getattr(obj, name, default)
    try:
        return value() if callable(value) else value
    except Exception:
        return default


def curve_params(curve):
    first = _prop(curve, "FirstParameter", None)
    last = _prop(curve, "LastParameter", None)
    if first is None or last is None:
        knots = _prop(curve, "getKnots", None)
        if not knots:
            raise ValueError("Не удалось определить параметры B-сплайна.")
        first, last = knots[0], knots[-1]
    first, last = float(first), float(last)
    if not (first < last) or last - first <= EPS:
        raise ValueError("Вырожденное ребро.")
    return first, last


def point(curve, u):
    p = curve.value(float(u))
    return V(p.x, p.y, p.z)


def derivative1(curve, u, first, last):
    span = last - first
    h = max(span * 1e-5, 1e-12)
    if u + 2.0 * h <= last:
        p0 = point(curve, u)
        p1 = point(curve, u + h)
        p2 = point(curve, u + 2.0 * h)
        return (p0 * -3.0 + p1 * 4.0 - p2) * (0.5 / h)
    if u - 2.0 * h >= first:
        p0 = point(curve, u)
        p1 = point(curve, u - h)
        p2 = point(curve, u - 2.0 * h)
        return (p0 * 3.0 - p1 * 4.0 + p2) * (0.5 / h)
    h = min(h, span * 0.25)
    if h <= 0:
        raise ValueError("Сплайн вырожден.")
    lo = max(first, u - h)
    hi = min(last, u + h)
    if hi <= lo:
        raise ValueError("Сплайн вырожден.")
    return (point(curve, hi) - point(curve, lo)) * (1.0 / (hi - lo))


def to_shape(curve):
    if hasattr(curve, "toShape"):
        return curve.toShape()
    return Part.Edge(curve)


def is_periodic(curve):
    return _flag(curve, "isPeriodic")


def curve_endpoints(curve):
    first, last = curve_params(curve)
    return point(curve, first), point(curve, last)


def is_closed_curve(curve):
    if _flag(curve, "isPeriodic") or _flag(curve, "isClosed"):
        return True
    a, b = curve_endpoints(curve)
    return (a - b).Length <= EPS


def _circumcenter(a, b, c):
    ax, ay = a.x, a.y
    bx, by = b.x, b.y
    cx, cy = c.x, c.y
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) <= 1e-12:
        return None
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    return ux, uy


def circle_from_spline(curve):
    """Возвращает Part.Circle, если замкнутый сплайн точно задаёт окружность."""
    if not is_closed_curve(curve):
        return None
    first, last = curve_params(curve)
    count = 32
    pts = [point(curve, first + (last - first) * i / float(count))
           for i in range(count)]
    center = None
    for i, j, k in ((0, count // 3, 2 * count // 3),
                    (1, count // 3 + 1, 2 * count // 3 + 1),
                    (0, count // 4, count // 2)):
        center = _circumcenter(pts[i], pts[j], pts[k])
        if center is not None:
            break
    if center is None:
        return None
    cx, cy = center
    radius = sqrt((pts[0].x - cx) ** 2 + (pts[0].y - cy) ** 2)
    if radius <= EPS:
        return None
    if any(abs(p.z) > EPS for p in pts):
        return None
    tol = max(EPS, radius * 1e-9)
    for p in pts:
        r = sqrt((p.x - cx) ** 2 + (p.y - cy) ** 2)
        if abs(r - radius) > tol:
            return None
    return Part.Circle(V(cx, cy, 0), Z, radius)


class SplineData:
    """Ориентированный доступ к B-сплайну; t меняется от 0 до 1 по обходу."""

    def __init__(self, curve, reverse=False, u0=None, u1=None):
        self.curve = curve
        self.first, self.last = curve_params(curve)
        full = (u0 is None or u1 is None)
        if full:
            self.u0 = self.last if reverse else self.first
            self.u1 = self.first if reverse else self.last
        else:
            self.u0 = float(u0)
            self.u1 = float(u1)
        self.reverse = bool(reverse) or (self.u1 < self.u0)
        self.span = abs(self.u1 - self.u0)
        if self.span <= EPS:
            raise ValueError("Вырожденное ребро.")
        self.full = full
        self.periodic = bool(full and is_periodic(curve))
        self.closed = bool(full and is_closed_curve(curve))

    def u(self, t):
        return self.u0 + (self.u1 - self.u0) * float(t)

    def point(self, t):
        return point(self.curve, self.u(t))

    def derivative(self, t):
        u = self.u(t)
        return derivative1(self.curve, u, self.first, self.last) * (self.u1 - self.u0)

    def speed(self, t):
        return self.derivative(t).Length

    def tangent(self, t):
        d = self.derivative(t)
        n = d.Length
        if n <= EPS:
            raise ValueError("Сплайн вырожден.")
        return d * (1.0 / n)


def build_bspline(poles, mults, knots, degree, periodic=False, weights=None):
    poles = [V(p.x, p.y, p.z) for p in poles]
    if weights is None:
        weights = [1.0] * len(poles)
    errors = []
    variants = (
        (poles, list(mults), list(knots), bool(periodic), int(degree), list(weights), True),
        (poles, list(mults), list(knots), bool(periodic), int(degree), list(weights)),
        (poles, list(mults), list(knots), bool(periodic), int(degree)),
    )
    for args in variants:
        curve = Part.BSplineCurve()
        try:
            curve.buildFromPolesMultsKnots(*args)
            return curve
        except Exception as exc:
            errors.append(exc)
    raise ValueError("Не удалось построить B-сплайн. {}".format(errors[-1] if errors else ""))


def _find_span(knots, n_poles, degree, u):
    n = n_poles - 1
    if u >= knots[n + 1]:
        return n
    if u <= knots[degree]:
        return degree
    low = degree
    high = n + 1
    mid = (low + high) // 2
    while u < knots[mid] or u >= knots[mid + 1]:
        if u < knots[mid]:
            high = mid
        else:
            low = mid
        mid = (low + high) // 2
    return mid


def _basis_row(knots, n_poles, degree, u):
    span = _find_span(knots, n_poles, degree, u)
    n = [0.0] * (degree + 1)
    left = [0.0] * (degree + 1)
    right = [0.0] * (degree + 1)
    n[0] = 1.0
    for j in range(1, degree + 1):
        left[j] = u - knots[span + 1 - j]
        right[j] = knots[span + j] - u
        saved = 0.0
        for r in range(j):
            denom = right[r + 1] + left[j - r]
            temp = n[r] / denom if abs(denom) > 1e-15 else 0.0
            n[r] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        n[j] = saved
    row = [0.0] * n_poles
    for j in range(degree + 1):
        idx = span - degree + j
        if 0 <= idx < n_poles:
            row[idx] = n[j]
    return row


def _solve(matrix, rhs):
    size = len(matrix)
    if size == 0:
        raise ValueError("Недостаточно данных для построения смещения сплайна.")
    for col in range(size):
        pivot = max(range(col, size), key=lambda r: abs(matrix[r][col]))
        if abs(matrix[pivot][col]) < 1e-14:
            raise ValueError("Не удалось построить гладкое смещение сплайна.")
        if pivot != col:
            matrix[col], matrix[pivot] = matrix[pivot], matrix[col]
            rhs[col], rhs[pivot] = rhs[pivot], rhs[col]
        pv = matrix[col][col]
        for row in range(col + 1, size):
            if matrix[row][col] == 0.0:
                continue
            factor = matrix[row][col] / pv
            matrix[row][col] = 0.0
            for c in range(col + 1, size):
                matrix[row][c] -= factor * matrix[col][c]
            rhs[row] = rhs[row] - rhs[col] * factor
    result = [V(0, 0, 0)] * size
    for row in range(size - 1, -1, -1):
        value = rhs[row]
        for col in range(row + 1, size):
            if matrix[row][col]:
                value = value - result[col] * matrix[row][col]
        denom = matrix[row][row]
        if abs(denom) < 1e-14:
            raise ValueError("Не удалось построить гладкое смещение сплайна.")
        result[row] = value * (1.0 / denom)
    return result


def _interpolate_open(samples, targets, d0, d1):
    if len(samples) < 3:
        raise ValueError("Недостаточно точек для смещения сплайна.")
    m = len(samples) - 1
    n_poles = m + 3
    unique_knots = [0.0] + list(samples[1:-1]) + [1.0]
    mults = [4] + [1] * (m - 1) + [4]
    knots = []
    for value, mult in zip(unique_knots, mults):
        knots.extend([value] * mult)
    poles = [V(0, 0, 0)] * n_poles
    poles[0] = targets[0]
    poles[1] = targets[0] + d0 * (samples[1] / 3.0)
    poles[n_poles - 1] = targets[-1]
    poles[n_poles - 2] = targets[-1] - d1 * ((1.0 - samples[-2]) / 3.0)
    free = list(range(2, n_poles - 2))
    if not free:
        raise ValueError("Недостаточно данных для смещения сплайна.")
    fixed = (0, 1, n_poles - 2, n_poles - 1)
    matrix, rhs = [], []
    for k in range(1, m):
        row = _basis_row(knots, n_poles, 3, samples[k])
        value = targets[k]
        for idx in fixed:
            coeff = row[idx]
            if coeff:
                value = value - poles[idx] * coeff
        matrix.append([row[idx] for idx in free])
        rhs.append(value)
    solution = _solve(matrix, rhs)
    for idx, value in zip(free, solution):
        poles[idx] = value
    return build_bspline(poles, mults, unique_knots, 3, periodic=False)


def _initial_samples(required, initial):
    initial = max(4, int(initial))
    keys = [0.0, 1.0]
    for value in required:
        value = float(value)
        if 1e-5 < value < 1.0 - 1e-5:
            keys.append(value)
    keys = sorted(set(keys))
    samples = []
    for i in range(len(keys) - 1):
        a, b = keys[i], keys[i + 1]
        parts = max(1, int(round((b - a) * float(initial))))
        for j in range(parts + 1):
            x = a + (b - a) * j / float(parts)
            if not samples or abs(x - samples[-1]) > 1e-12:
                samples.append(x)
    samples[0], samples[-1] = 0.0, 1.0
    return samples


def _fit_open_curve(target_p, d0, d1, tol, initial=9, max_points=180,
                    required=(), tangents=()):
    samples = _initial_samples(required, initial)
    tangent_checks = [(float(x), t) for x, t in tangents if 1e-5 < float(x) < 1.0 - 1e-5]
    for _ in range(16):
        targets = [target_p(x) for x in samples]
        curve = _interpolate_open(samples, targets, d0, d1)
        first, last = curve_params(curve)
        additions = []
        for i in range(len(samples) - 1):
            a, b = samples[i], samples[i + 1]
            for frac in (0.25, 0.5, 0.75):
                x = a + (b - a) * frac
                q = target_p(x)
                r = point(curve, first + (last - first) * x)
                if (q - r).Length > tol:
                    additions.append(x)
        for x, expected_tangent in tangent_checks:
            param = first + (last - first) * x
            derivative = derivative1(curve, param, first, last)
            length = derivative.Length
            if length <= EPS:
                additions.extend([max(0.0, x - 1e-4), min(1.0, x + 1e-4)])
                continue
            cosine = (derivative * (1.0 / length)).dot(expected_tangent)
            if cosine < TANGENT_DOT:
                index = min(range(len(samples)), key=lambda k: abs(samples[k] - x))
                left = samples[index] - samples[index - 1] if index > 0 else samples[index]
                right = (samples[index + 1] - samples[index]
                         if index + 1 < len(samples) else 1.0 - samples[index])
                gap = min(left, right)
                if gap <= 0:
                    gap = max(left, right)
                delta = max(gap * 0.3, 1e-5)
                for candidate in (x - delta, x + delta):
                    if 0.0 < candidate < 1.0:
                        additions.append(candidate)
        additions = sorted(x for x in additions if 0.0 < x < 1.0)
        unique = []
        for x in additions:
            if all(abs(x - y) > 1e-9 for y in samples + unique):
                unique.append(x)
        if not unique:
            return curve
        if len(samples) + len(unique) > max_points:
            raise ValueError("Не удалось аппроксимировать смещение сплайна с точностью 0,001 мм.")
        samples = sorted(samples + unique)
    raise ValueError("Не удалось аппроксимировать смещение сплайна с точностью 0,001 мм.")


def _point_segment_distance(point_value, a, b):
    dx = b.x - a.x
    dy = b.y - a.y
    den = dx * dx + dy * dy
    if den <= 1e-24:
        return sqrt((point_value.x - a.x) ** 2 + (point_value.y - a.y) ** 2)
    t = ((point_value.x - a.x) * dx + (point_value.y - a.y) * dy) / den
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    qx = a.x + t * dx
    qy = a.y + t * dy
    return sqrt((point_value.x - qx) ** 2 + (point_value.y - qy) ** 2)


def _point_to_polyline(point_value, points):
    if not points:
        return float("inf")
    if len(points) == 1:
        return (point_value - points[0]).Length
    return min(_point_segment_distance(point_value, points[i], points[i + 1])
               for i in range(len(points) - 1))


def _dist_point_shape(point_value, shape):
    try:
        result = Part.Vertex(point_value).distToShape(shape)
        if isinstance(result, (tuple, list)):
            return float(result[0])
        return float(result)
    except Exception:
        return None


def _periodic_error(curve, target, samples, stop):
    shape = to_shape(curve)
    curve_poly = None
    max_error = 0.0
    count = max(96, int(samples))
    for i in range(count):
        q = target(i / float(count))
        dist = _dist_point_shape(q, shape)
        if dist is None:
            if curve_poly is None:
                first, last = curve_params(curve)
                curve_poly = [point(curve, first + (last - first) * j / 512.0)
                              for j in range(513)]
            dist = _point_to_polyline(q, curve_poly)
        if dist > max_error:
            max_error = dist
        if max_error > stop:
            return max_error
    return max_error


def _fit_periodic_offset(sd, d):
    def target(t):
        return sd.point(t) + Z.cross(sd.tangent(t)) * d

    count = 16
    for _ in range(6):
        pts = [target(i / float(count)) for i in range(count)]
        curve = Part.BSplineCurve()
        try:
            curve.interpolate(pts, True, 1e-7)
        except TypeError:
            try:
                curve.interpolate(pts, True)
            except Exception as exc:
                raise ValueError("Не удалось построить периодическое смещение: {}".format(exc))
        except Exception as exc:
            raise ValueError("Не удалось построить периодическое смещение: {}".format(exc))
        if not is_closed_curve(curve):
            raise ValueError("Периодическое смещение не замкнуто.")
        error = _periodic_error(curve, target, max(96, count * 3), FIT_TOL)
        if error <= FIT_TOL:
            return curve
        count *= 2
    raise ValueError("Не удалось аппроксимировать смещение периодического сплайна.")


def _check_regularity(sd, d):
    if abs(d) <= EPS:
        return
    params = set(i / 64.0 for i in range(1, 64))
    knots = _prop(sd.curve, "getKnots", None)
    if knots:
        denom = sd.u1 - sd.u0
        if abs(denom) > EPS:
            for uk in knots:
                t = (float(uk) - sd.u0) / denom
                if 0.0 < t < 1.0:
                    params.add(t)
    h = 1e-4
    for t in sorted(params):
        t1 = max(0.0, t - h)
        t2 = min(1.0, t + h)
        if t2 - t1 <= 1e-12:
            continue
        tangent = sd.tangent(t)
        speed = sd.speed(t)
        if speed <= EPS:
            raise ValueError("Сплайн вырожден.")
        q1 = sd.point(t1) + Z.cross(sd.tangent(t1)) * d
        q2 = sd.point(t2) + Z.cross(sd.tangent(t2)) * d
        factor = (q2 - q1).dot(tangent) / ((t2 - t1) * speed)
        if factor <= 1e-6:
            raise ValueError("Смещение сплайна образует излом или исчезает. Уменьшите толщину.")


def _target_factory(sd, d, margin):
    t0 = sd.tangent(0.0)
    t1 = sd.tangent(1.0)
    speed0 = sd.speed(0.0)
    speed1 = sd.speed(1.0)
    if speed0 <= EPS or speed1 <= EPS:
        raise ValueError("Сплайн вырожден.")
    p0 = sd.point(0.0)
    p1 = sd.point(1.0)
    e0 = margin / speed0 if margin > 0 else 0.0
    e1 = margin / speed1 if margin > 0 else 0.0
    tmin = -e0
    tmax = 1.0 + e1
    tspan = tmax - tmin
    if tspan <= EPS:
        raise ValueError("Сплайн вырожден.")

    def source_at(t):
        if t < 0.0:
            return p0 + t0 * (t * speed0), t0
        if t > 1.0:
            return p1 + t1 * ((t - 1.0) * speed1), t1
        return sd.point(t), sd.tangent(t)

    def target_t(t):
        p, tangent = source_at(t)
        return p + Z.cross(tangent) * d

    def target_p(x):
        return target_t(tmin + x * tspan)

    d0 = t0 * (speed0 * tspan)
    d1 = t1 * (speed1 * tspan)
    return target_t, target_p, tmin, tmax, tspan, d0, d1


def _seam_smooth(sd):
    try:
        if (sd.point(0.0) - sd.point(1.0)).Length > EPS:
            return False
        return sd.tangent(0.0).dot(sd.tangent(1.0)) >= 1.0 - 1e-6
    except Exception:
        return False


def make_offset(sd, d, margin_scale=1.0):
    _check_regularity(sd, d)
    if sd.closed and (sd.periodic or _seam_smooth(sd)):
        curve = _fit_periodic_offset(sd, d)
        first, last = curve_params(curve)
        return curve, first, last, True
    base = max(2.0 * abs(d), 1.0)
    margin = base * float(margin_scale)
    _, target_p, tmin, tmax, tspan, d0, d1 = _target_factory(sd, d, margin)
    p0n = (0.0 - tmin) / tspan
    p1n = (1.0 - tmin) / tspan
    curve = _fit_open_curve(
        target_p, d0, d1, FIT_TOL,
        required=(p0n, p1n),
        tangents=((p0n, sd.tangent(0.0)), (p1n, sd.tangent(1.0))))
    first, last = curve_params(curve)

    def mapped(x):
        return first + (last - first) * x

    p0 = mapped(p0n)
    p1 = mapped(p1n)
    return curve, p0, p1, False


def closest_parameter(curve, target_point, lo, hi):
    if hi <= lo:
        raise ValueError("Контур исчезает. Уменьшите толщину.")
    count = 64
    best_t, best_d = lo, None
    for i in range(count + 1):
        t = lo + (hi - lo) * i / float(count)
        dist = (point(curve, t) - target_point).Length
        if best_d is None or dist < best_d:
            best_d, best_t = dist, t
    step = (hi - lo) / float(count)
    a = max(lo, best_t - step)
    b = min(hi, best_t + step)
    if b <= a:
        return best_t, best_d
    gr = (sqrt(5.0) - 1.0) / 2.0
    c = b - gr * (b - a)
    d = a + gr * (b - a)
    fc = (point(curve, c) - target_point).Length
    fd = (point(curve, d) - target_point).Length
    for _ in range(60):
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - gr * (b - a)
            fc = (point(curve, c) - target_point).Length
        else:
            a, c, fc = c, d, fd
            d = a + gr * (b - a)
            fd = (point(curve, d) - target_point).Length
    t = 0.5 * (a + b)
    dist = (point(curve, t) - target_point).Length
    if best_d is not None and best_d < dist:
        return best_t, best_d
    return t, dist


def subcurve_shape(curve, p0, p1):
    first, last = curve_params(curve)
    if p1 < p0:
        p0, p1 = p1, p0
    if p0 <= first + EPS and p1 >= last - EPS:
        return to_shape(curve)
    try:
        if hasattr(curve, "copy"):
            trimmed = curve.copy()
        else:
            trimmed = Part.BSplineCurve(curve)
        trimmed.segment(p0, p1)
        return to_shape(trimmed)
    except Exception:
        pass
    span = p1 - p0
    if span <= EPS:
        raise ValueError("Контур исчезает. Уменьшите толщину.")

    def target(x):
        return point(curve, p0 + span * x)

    d0 = derivative1(curve, p0, first, last) * span
    d1 = derivative1(curve, p1, first, last) * span
    fitted = _fit_open_curve(target, d0, d1, FIT_TOL * 0.5, initial=9, max_points=140)
    return to_shape(fitted)


def _adaptive_polyline(func, flat_tol=1e-3, max_points=800, max_depth=10):
    initial = 16
    params = [i / float(initial) for i in range(initial + 1)]
    values = [func(x) for x in params]
    out = [values[0]]
    count = [1]

    def rec(t0, q0, t1, q1, depth):
        if count[0] >= max_points:
            return
        tm = 0.5 * (t0 + t1)
        qm = func(tm)
        if depth >= max_depth or _point_segment_distance(qm, q0, q1) <= flat_tol:
            out.append(q1)
            count[0] += 1
            return
        rec(t0, q0, tm, qm, depth + 1)
        rec(tm, qm, t1, q1, depth + 1)

    for i in range(initial):
        rec(params[i], values[i], params[i + 1], values[i + 1], 0)
    return out


def _orientation(a, b, c):
    return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)


def _polyline_self_intersects(points, closed):
    segments = len(points) - 1
    if segments < 2:
        return False
    for i in range(segments):
        a, b = points[i], points[i + 1]
        minx1, maxx1 = sorted((a.x, b.x))
        miny1, maxy1 = sorted((a.y, b.y))
        for j in range(i + 1, segments):
            if j == i + 1:
                continue
            if closed and i == 0 and j == segments - 1:
                continue
            c, d = points[j], points[j + 1]
            minx2, maxx2 = sorted((c.x, d.x))
            miny2, maxy2 = sorted((c.y, d.y))
            if maxx1 < minx2 - EPS or maxx2 < minx1 - EPS:
                continue
            if maxy1 < miny2 - EPS or maxy2 < miny1 - EPS:
                continue
            o1 = _orientation(a, b, c)
            o2 = _orientation(a, b, d)
            o3 = _orientation(c, d, a)
            o4 = _orientation(c, d, b)
            if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and \
               ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
                return True
            if (_point_segment_distance(c, a, b) <= EPS or
                    _point_segment_distance(d, a, b) <= EPS or
                    _point_segment_distance(a, c, d) <= EPS or
                    _point_segment_distance(b, c, d) <= EPS):
                return True
    return False


def part_self_intersects(part, closed=False):
    if part.source is not None:
        func = part.data.point
        is_closed = bool(closed) or part.data.closed
    else:
        first, last = curve_params(part.geom)
        lo, hi = part.p0, part.p1
        func = lambda x: point(part.geom, lo + (hi - lo) * x)
        is_closed = bool(closed) or part.periodic_curve
    pts = _adaptive_polyline(func)
    if len(pts) < 2:
        return False
    if is_closed and (pts[0] - pts[-1]).Length <= EPS:
        pass
    return _polyline_self_intersects(pts, is_closed)


class SplineSegment:
    """Сегмент контура по B-сплайну: исходный или смещённый."""

    is_spline = True

    def __init__(self):
        self.source = None
        self.reverse = False
        self.data = None
        self.geom = None
        self.p0 = None
        self.p1 = None
        self.periodic_curve = False
        self.closed_source = False
        self.a = V(0, 0, 0)
        self.b = V(0, 0, 0)

    @classmethod
    def from_source(cls, curve, reverse=False, a=None, b=None, u0=None, u1=None,
                    closed=None):
        obj = cls()
        obj.source = curve
        obj.reverse = bool(reverse)
        obj.data = SplineData(curve, obj.reverse, u0, u1)
        obj.reverse = obj.data.reverse
        obj.geom = None
        obj.periodic_curve = False
        if closed is None:
            full = (u0 is None and u1 is None)
            closed = bool(obj.data.closed and full)
        obj.closed_source = bool(closed)
        obj.a = a if a is not None else obj.data.point(0.0)
        obj.b = b if b is not None else obj.data.point(1.0)
        return obj

    @classmethod
    def from_offset(cls, curve, p0, p1, periodic_curve=False, closed_source=False):
        obj = cls()
        obj.source = None
        obj.reverse = False
        obj.data = None
        obj.geom = curve
        obj.p0 = float(p0)
        obj.p1 = float(p1)
        obj.periodic_curve = bool(periodic_curve)
        obj.closed_source = bool(closed_source)
        obj.a = point(curve, obj.p0)
        obj.b = obj.a if obj.periodic_curve else point(curve, obj.p1)
        return obj

    def full_edge_shape(self):
        if self.source is not None:
            lo = min(self.data.u0, self.data.u1)
            hi = max(self.data.u0, self.data.u1)
            first, last = curve_params(self.source)
            if lo <= first + EPS and hi >= last - EPS:
                shape = to_shape(self.source)
            else:
                shape = subcurve_shape(self.source, lo, hi)
            if self.data.u1 < self.data.u0:
                shape.reverse()
            return shape
        return to_shape(self.geom)

    def edge(self):
        if self.source is not None:
            return self.full_edge_shape()
        if self.periodic_curve:
            return to_shape(self.geom)
        return subcurve_shape(self.geom, self.p0, self.p1)

    def _closest_source_t(self, target_point):
        sd = self.data
        count = 48
        best_t, best_d = 0.0, None
        for i in range(count + 1):
            t = i / float(count)
            dist = (sd.point(t) - target_point).Length
            if best_d is None or dist < best_d:
                best_d, best_t = dist, t
        step = 1.0 / float(count)
        a = max(0.0, best_t - step)
        b = min(1.0, best_t + step)
        gr = (sqrt(5.0) - 1.0) / 2.0
        c = b - gr * (b - a)
        d = a + gr * (b - a)
        fc = (sd.point(c) - target_point).Length
        fd = (sd.point(d) - target_point).Length
        for _ in range(50):
            if fc < fd:
                b, d, fd = d, c, fc
                c = b - gr * (b - a)
                fc = (sd.point(c) - target_point).Length
            else:
                a, c, fc = c, d, fd
                d = a + gr * (b - a)
                fd = (sd.point(d) - target_point).Length
        return 0.5 * (a + b)

    def tangent(self, p):
        if self.source is not None:
            if (p - self.a).Length <= EPS:
                return self.data.tangent(0.0)
            if (p - self.b).Length <= EPS:
                return self.data.tangent(1.0)
            return self.data.tangent(self._closest_source_t(p))
        if (p - self.a).Length <= EPS:
            u = self.p0
        elif (p - self.b).Length <= EPS:
            u = self.p1
        else:
            u, _ = closest_parameter(self.geom, p, self.p0, self.p1)
        first, last = curve_params(self.geom)
        d = derivative1(self.geom, u, first, last)
        length = d.Length
        if length <= EPS:
            raise ValueError("Сплайн вырожден.")
        return d * (1.0 / length)

    def shifted(self, d, margin_scale=1.0):
        if self.source is None:
            raise ValueError("Внутренняя ошибка смещения сплайна.")
        curve, p0, p1, periodic_curve = make_offset(self.data, float(d), margin_scale)
        return SplineSegment.from_offset(curve, p0, p1, periodic_curve=periodic_curve,
                                         closed_source=self.data.closed)

    def trim_start(self, target_point):
        if self.source is not None:
            raise ValueError("Внутренняя ошибка обрезки сплайна.")
        first, _ = curve_params(self.geom)
        p, dist = closest_parameter(self.geom, target_point, first, self.p1)
        if dist > TRIM_TOL:
            raise NeedExtension()
        if p >= self.p1 - EPS:
            raise ValueError("Контур исчезает. Уменьшите толщину.")
        self.p0 = p
        self.a = point(self.geom, p)

    def trim_end(self, target_point):
        if self.source is not None:
            raise ValueError("Внутренняя ошибка обрезки сплайна.")
        _, last = curve_params(self.geom)
        p, dist = closest_parameter(self.geom, target_point, self.p0, last)
        if dist > TRIM_TOL:
            raise NeedExtension()
        if p <= self.p0 + EPS:
            raise ValueError("Контур исчезает. Уменьшите толщину.")
        self.p1 = p
        self.b = point(self.geom, p)

    def snap_closed(self):
        if self.source is not None:
            return
        if self.periodic_curve:
            self.a = self.b = point(self.geom, self.p0)
            return
        if (self.a - self.b).Length <= EPS:
            common = (self.a + self.b) * 0.5
            self.a = common
            self.b = common

    def sample(self, count=16):
        count = max(2, int(count))
        if self.source is not None:
            return [self.data.point(i / float(count)) for i in range(count + 1)]
        return [point(self.geom, self.p0 + (self.p1 - self.p0) * i / float(count))
                for i in range(count + 1)]

    def edge_length(self):
        shape = self.edge()
        try:
            return float(shape.Length)
        except Exception:
            pts = self.sample(64)
            return sum((pts[i] - pts[i + 1]).Length for i in range(len(pts) - 1))


def split_spline_edges(part, pieces=8):
    """Разбивает гладкое B-сплайн-ребро на участки для устойчивого интегрирования."""
    if part.source is not None:
        curve = part.source
        u0, u1 = part.data.u0, part.data.u1
    else:
        curve = part.geom
        u0, u1 = part.p0, part.p1
    lo, hi = sorted((float(u0), float(u1)))
    if hi - lo <= EPS:
        return [part.edge()]
    count = max(2, int(pieces or 8))
    result = []
    try:
        for k in range(count):
            a = lo + (hi - lo) * k / float(count)
            b = lo + (hi - lo) * (k + 1) / float(count)
            if hasattr(curve, "copy"):
                trimmed = curve.copy()
            else:
                trimmed = Part.BSplineCurve(curve)
            trimmed.segment(a, b)
            result.append(to_shape(trimmed))
    except Exception:
        return [part.edge()]
    if u1 < u0:
        result.reverse()
        for edge in result:
            edge.reverse()
    return result


def is_spline(obj):
    return isinstance(obj, SplineSegment)


def smoothstep_polygon(points):
    """Площадь ориентированного многоугольника в плоскости XY."""
    if len(points) < 3:
        return 0.0
    area = 0.0
    for i, p in enumerate(points):
        q = points[(i + 1) % len(points)]
        area += p.x * q.y - q.x * p.y
    return 0.5 * area


def point_in_polygon(point_value, polygon):
    if len(polygon) < 3:
        return False
    px, py = point_value.x, point_value.y
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i].x, polygon[i].y
        xj, yj = polygon[j].x, polygon[j].y
        if ((yi > py) != (yj > py)):
            cross = (xj - xi) * (py - yi) / (yj - yi) + xi
            if px < cross:
                inside = not inside
        j = i
    return inside
```

### `thinfeature/geometry.py` (изменённый файл)

```python
"""Полоса в локальной плоскости эскиза. Все длины в мм."""
from dataclasses import dataclass
from math import atan2, cos, sin, pi, isfinite

from FreeCAD import Vector as V
import Part

from . import splines as sp

Z = V(0, 0, 1)
EPS = 1e-7


@dataclass
class Segment:
    a: V
    b: V
    center: object = None
    sign: int = 0

    def tangent(self, p):
        return (Z.cross(p-self.center)*self.sign if self.sign else self.b-self.a).normalize()

    def shifted(self, d, margin_scale=1.0):
        if self.sign and (self.a-self.center).Length - self.sign*d <= EPS:
            raise ValueError("Внутренний радиус исчезает. Уменьшите толщину.")
        return Segment(*(p+Z.cross(self.tangent(p))*d for p in (self.a, self.b)),
                       self.center, self.sign)

    def curve(self):
        if self.sign:
            return Part.Circle(self.center, Z, (self.a-self.center).Length)
        return Part.Line(self.a, self.b)

    def edge(self):
        if not self.sign:
            return Part.makeLine(self.a, self.b)
        u, v = self.a-self.center, self.b-self.center
        angle = atan2(u.cross(v).z*self.sign, u.dot(v)) % (2*pi)

        mid = self.center + u*cos(angle/2) + Z.cross(u)*(self.sign*sin(angle/2))
        return Part.Arc(self.a, mid, self.b).toShape()

    def sample(self, count=16):
        count = max(2, int(count))
        if not self.sign:
            return [self.a + (self.b-self.a)*(i/float(count)) for i in range(count+1)]
        u, v = self.a-self.center, self.b-self.center
        angle = atan2(u.cross(v).z*self.sign, u.dot(v)) % (2*pi)
        points = []
        for i in range(count+1):
            f = i/float(count)
            points.append(self.center + u*cos(f*angle) +
                          Z.cross(u)*(self.sign*sin(f*angle)))
        return points


@dataclass
class Profile:
    parts: list
    closed: bool
    anchor: str
    circle: object = None


def _is_spline(part):
    return bool(getattr(part, "is_spline", False))


def _closed_spline_profile(curve):
    first, last = sp.curve_params(curve)
    a = sp.point(curve, first)
    b = sp.point(curve, last)
    if (a-b).Length > EPS:
        raise ValueError("Незамкнутый сплайн не может быть отдельным контуром.")
    circle = sp.circle_from_spline(curve)
    if circle is not None:
        return Profile([], True, "", circle)
    data = sp.SplineData(curve, False)
    smooth_seam = False
    try:
        smooth_seam = data.tangent(0.0).dot(data.tangent(1.0)) >= 1.0 - 1e-6
    except Exception:
        smooth_seam = False
    if smooth_seam:
        segment = sp.SplineSegment.from_source(curve, False, a=a, b=b, closed=True)
        if segment.edge_length() <= EPS:
            raise ValueError("Вырожденное ребро.")
        parts = [segment]
    else:
        mid_u = 0.5*(first+last)
        middle = sp.point(curve, mid_u)
        first_part = sp.SplineSegment.from_source(curve, False, a=a, b=middle,
                                                   u0=first, u1=mid_u, closed=False)
        second_part = sp.SplineSegment.from_source(curve, False, a=middle, b=b,
                                                    u0=mid_u, u1=last, closed=False)
        if first_part.edge_length() <= EPS or second_part.edge_length() <= EPS:
            raise ValueError("Вырожденное ребро.")
        parts = [first_part, second_part]
    wire(parts, True)
    return Profile(parts, True, "")


def profile(items, anchor=""):
    if not items:
        raise ValueError("В эскизе нет рабочих линий.")
    if any(isinstance(g, Part.Circle) for _, g in items):
        if len(items) != 1:
            raise ValueError("Оставьте один контур.")
        return Profile([], True, "", items[0][1])
    for _, g in items:
        if not isinstance(g, (Part.LineSegment, Part.ArcOfCircle, Part.BSplineCurve)):
            raise ValueError("Допустимы только отрезки, дуги, окружности и B-сплайны.")
    for _, g in items:
        if isinstance(g, Part.BSplineCurve) and sp.is_closed_curve(g):
            if len(items) != 1:
                raise ValueError("В эскизе несколько отдельных контуров. Оставьте один.")
            return _closed_spline_profile(g)
    nodes, links, ends = [], [], {}
    for key, g in items:
        if isinstance(g, Part.BSplineCurve):
            start, end = sp.curve_endpoints(g)
        else:
            start, end = g.StartPoint, g.EndPoint
        for i, p in enumerate((start, end)):
            hits = [j for j, q in enumerate(nodes) if (p-q).Length <= EPS]
            if len(hits) > 1:
                raise ValueError("Неоднозначный стык.")
            if not hits:
                nodes.append(p)
                links.append([])
            j = hits[0] if hits else len(nodes)-1
            links[j].append((key, i, g))
            ends[key, i] = j
        if ends[key, 0] == ends[key, 1]:
            raise ValueError("Вырожденное ребро.")
    if any(len(row) > 2 for row in links):
        raise ValueError("Ветвление контура.")
    tips = [j for j, row in enumerate(links) if len(row) == 1]
    if len(tips) not in (0, 2):
        if len(tips) == 4:
            raise ValueError("В эскизе два отдельных контура. Оставьте один.")
        raise ValueError("Оставьте один связный контур без разрывов.")
    names = {f"{links[j][0][0]}:{links[j][0][1]}": j for j in tips}
    if tips and anchor and anchor not in names:
        raise ValueError("Начало потеряно. Задайте направление заново на панели.")
    j = names[anchor] if tips and anchor else min(tips or [0], key=lambda k: (nodes[k].x, nodes[k].y))
    used, parts = set(), []
    for _ in items:
        option = next((x for x in links[j] if x[0] not in used), None)
        if not option:
            raise ValueError("В эскизе несколько отдельных контуров.")
        key, i, g = option
        if not parts:
            anchor = f"{key}:{i}" if tips else ""
        used.add(key)
        k = ends[key, 1-i]
        if isinstance(g, Part.BSplineCurve):
            s = sp.SplineSegment.from_source(g, reverse=(i == 1),
                                             a=nodes[j], b=nodes[k])
        elif isinstance(g, Part.ArcOfCircle):
            s = Segment(nodes[j], nodes[k], center=g.Location,
                        sign=(1 if g.Axis.z > 0 else -1)*(1-2*i))
        else:
            s = Segment(nodes[j], nodes[k])
        parts.append(s)
        j = k
    wire(parts, not tips)
    return Profile(parts, not tips, anchor)


def _part_edges(part):
    if _is_spline(part):
        return sp.split_spline_edges(part, 8)
    return [part.edge()]


def wire(parts, closed):
    check_edges = [s.edge() for s in parts]
    for s in parts:
        if _is_spline(s):
            single_closed = (closed and len(parts) == 1 and
                             (getattr(s, "closed_source", False) or
                              getattr(s, "periodic_curve", False)))
            if sp.part_self_intersects(s, single_closed):
                raise ValueError("Самопересечение сплайна.")
    for i, e in enumerate(check_edges):
        for j, other in enumerate(check_edges[:i]):
            allowed = []
            if j == i-1:
                allowed.append(parts[i].a)
            if closed and j == 0 and i == len(check_edges)-1:
                allowed.append(parts[i].b)
            overlap = 0.0
            try:
                common = e.common(other)
                if not common.isNull():
                    overlap = common.Length
            except Exception:
                overlap = 0.0
            points = []
            try:
                points = list(e.section(other).Vertexes)
            except Exception:
                points = []
            if overlap > EPS or any(
                    all((v.Point-p).Length > EPS for p in allowed)
                    for v in points):
                raise ValueError("Самопересечение или наложение рёбер.")
    edges = []
    for s in parts:
        edges.extend(_part_edges(s))
    w = Part.Wire(edges)
    if not w.isValid() or w.isClosed() != closed:
        raise ValueError("Некорректный контур.")
    return w


def _profile_sign(p):
    if any(_is_spline(s) for s in p.parts):
        points = []
        for s in p.parts:
            count = 48 if (_is_spline(s) or s.sign) else 1
            sample = s.sample(count)
            if points and (sample[0]-points[-1]).Length <= EPS:
                points.extend(sample[1:])
            else:
                points.extend(sample)
        area = sp.smoothstep_polygon(points)
        if abs(area) <= EPS:
            raise ValueError("Вырожденный контур.")
        return 1 if area > 0 else -1
    return 1 if Part.Face(wire(p.parts, True)).normalAt(0, 0).z > 0 else -1


def _full_intersection_shape(segment, d):
    if _is_spline(segment):
        return segment.full_edge_shape()
    if not segment.sign:
        direction = segment.b-segment.a
        length = direction.Length
        if length <= EPS:
            raise ValueError("Вырожденное ребро.")
        direction = direction*(1.0/length)
        span = max(1000.0, 100.0*max(1.0, abs(float(d)), length))
        middle = (segment.a+segment.b)*0.5
        return Part.makeLine(middle-direction*span, middle+direction*span)
    radius = (segment.a-segment.center).Length
    if radius <= EPS:
        raise ValueError("Внутренний радиус исчезает. Уменьшите толщину.")
    return Part.makeCircle(radius, segment.center, Z)


def _section_points(shape_a, shape_b):
    try:
        common = shape_a.common(shape_b)
        if not common.isNull() and common.Length > EPS:
            raise ValueError("Наложение границ смещения.")
    except ValueError:
        raise
    except Exception:
        pass
    try:
        section = shape_a.section(shape_b)
    except Exception:
        return []
    points = []
    for vertex in section.Vertexes:
        q = V(vertex.Point.x, vertex.Point.y, vertex.Point.z)
        if all((q-p).Length > EPS for p in points):
            points.append(q)
    return points


def _analytic_junction(a, b, pivot):
    hits = sorted((V(q.X, q.Y, q.Z) for q in a.curve().intersect(b.curve())),
                  key=lambda q: (q-pivot).Length)
    if not hits or (len(hits) > 1 and abs((hits[0]-pivot).Length -
                                         (hits[1]-pivot).Length) <= EPS):
        raise ValueError("Неоднозначный стык смещения.")
    return hits[0]


def _spline_junction(a, b, pivot, d):
    shape_a = _full_intersection_shape(a, d)
    shape_b = _full_intersection_shape(b, d)
    hits = _section_points(shape_a, shape_b)
    if not hits:
        return None
    hits = sorted(hits, key=lambda q: (q-pivot).Length)
    if len(hits) > 1 and abs((hits[0]-pivot).Length -
                             (hits[1]-pivot).Length) <= EPS:
        raise ValueError("Неоднозначный стык смещения.")
    return hits[0]


def _assign_end(segment, point_value):
    if _is_spline(segment):
        segment.trim_end(point_value)
    else:
        segment.b = point_value


def _assign_start(segment, point_value):
    if _is_spline(segment):
        segment.trim_start(point_value)
    else:
        segment.a = point_value


def _resolve_joints(p, parts, d):
    if p.closed and len(parts) == 1 and _is_spline(parts[0]):
        parts[0].snap_closed()
        return
    start = 0 if p.closed else 1
    for i in range(start, len(parts)):
        prev, cur = parts[i-1], parts[i]
        pivot = p.parts[i].a
        if (prev.b-cur.a).Length <= EPS:
            if _is_spline(prev) and not _is_spline(cur):
                cur.a = prev.b
            elif _is_spline(cur) and not _is_spline(prev):
                prev.b = cur.a
            continue
        if _is_spline(prev) or _is_spline(cur):
            hit = _spline_junction(prev, cur, pivot, d)
            if hit is None:
                raise sp.NeedExtension()
        else:
            hit = _analytic_junction(prev, cur, pivot)
        _assign_end(prev, hit)
        _assign_start(cur, hit)
        if _is_spline(prev) and not _is_spline(cur):
            cur.a = prev.b
        elif _is_spline(cur) and not _is_spline(prev):
            prev.b = cur.a


def _validate_offset_parts(p, parts):
    for s, original in zip(parts, p.parts):
        if _is_spline(s):
            if s.edge_length() <= EPS:
                raise ValueError("Контур исчезает. Уменьшите толщину.")
        elif (s.a-s.b).Length <= EPS or (
                not s.sign and (s.b-s.a).dot(original.b-original.a) <= 0):
            raise ValueError("Контур исчезает. Уменьшите толщину.")


def offset(p, d):
    last_need = None
    for scale in (1.0, 4.0, 16.0):
        try:
            parts = [s.shifted(d, scale) for s in p.parts]
            _resolve_joints(p, parts, d)
            _validate_offset_parts(p, parts)
            w = wire(parts, p.closed)
            return w, parts
        except sp.NeedExtension as exc:
            last_need = exc
            continue
    if last_need is not None:
        raise ValueError("Не удалось найти локальное пересечение границ смещения.")
    raise ValueError("Неоднозначный стык смещения.")


def _parts_polygon(parts):
    points = []
    for s in parts:
        count = 256 if (_is_spline(s) or s.sign) else 1
        sample = s.sample(count)
        if points and (sample[0]-points[-1]).Length <= EPS:
            points.extend(sample[1:])
        else:
            points.extend(sample)
    if len(points) > 1 and (points[0]-points[-1]).Length <= EPS:
        points.pop()
    return points


def _check_boundaries(outer, inner, outer_parts, inner_parts):
    try:
        common = outer.common(inner)
        if not common.isNull():
            if common.Length > EPS or common.Vertexes:
                raise ValueError("Границы смещения пересекаются.")
    except ValueError:
        raise
    except Exception:
        pass
    outer_poly = _parts_polygon(outer_parts)
    inner_poly = _parts_polygon(inner_parts)
    if len(outer_poly) < 3 or len(inner_poly) < 3:
        raise ValueError("Внутренняя граница исчезла.")
    for point_value in inner_poly:
        if not sp.point_in_polygon(point_value, outer_poly):
            raise ValueError("Внутренний контур исчезает. Уменьшите толщину.")


def build(p, side, t, height, reversed):
    if not all(isfinite(x) and x > 0 for x in (t, height)):
        raise ValueError("Толщина и высота должны быть положительными.")
    modes = ('Inside', 'Outside') if p.closed else ('Left', 'Right')
    if side not in (*modes, 'Symmetric'):
        raise ValueError("Выберите режим для этого типа контура.")
    lo, hi = {modes[0]: (0, t), modes[1]: (-t, 0), 'Symmetric': (-t/2, t/2)}[side]
    if p.closed:
        if p.circle is not None:
            if p.circle.Radius-hi <= EPS:
                raise ValueError(f"При толщине {t:g} мм внутренний контур исчезает.")
            outer, inner = [Part.Wire([Part.makeCircle(p.circle.Radius-d, p.circle.Location)])
                            for d in (lo, hi)]
        else:
            sign = _profile_sign(p)
            outer, outer_parts = offset(p, lo*sign)
            inner, inner_parts = offset(p, hi*sign)
            _check_boundaries(outer, inner, outer_parts, inner_parts)
        face = Part.makeFace([outer, inner], "Part::FaceMakerBullseye")
        if len(face.Faces) != 1 or len(face.Wires) != 2 or Part.Face(outer).Area <= Part.Face(inner).Area:
            raise ValueError("Внутренняя граница исчезла.")
    else:
        _, x = offset(p, lo)
        _, y = offset(p, hi)
        back = []
        for s in y[::-1]:
            sub_edges = _part_edges(s)
            for edge in sub_edges[::-1]:
                edge.reverse()
                back.append(edge)
        edges = []
        for s in x:
            edges.extend(_part_edges(s))
        edges.append(Part.makeLine(x[-1].b, y[-1].b))
        edges.extend(back)
        edges.append(Part.makeLine(y[0].a, x[0].a))
        face = Part.Face(Part.Wire(edges))
    solid = face.extrude(Z*(-height if reversed else height))
    if not face.isValid() or not solid.isValid() or len(solid.Solids) != 1 or solid.Volume <= 0:
        raise ValueError("Полоса пересекает себя. Проверьте толщину.")
    return solid.Solids[0]
```

### `tests/run.py` (изменённый файл)

```python
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import FreeCAD as App
import Part
import Sketcher
from thinfeature.geometry import profile, build

V = App.Vector
Z = V(0, 0, 1)
HEIGHT = 5
THICKNESS = 2
BOUNDARY_TOL = 1e-3
EXACT_TOL = 1e-5


def lines(*points):
    return [Part.LineSegment(V(*a), V(*b)) for a, b in zip(points, points[1:])]


def rect(w=40):
    return lines((0, 0), (w, 0), (w, 20), (0, 20), (0, 0))


def flag(obj, name):
    value = getattr(obj, name, None)
    if value is None:
        return False
    return bool(value() if callable(value) else value)


def bspline(poles, degree=3, knots=None, mults=None, weights=None, periodic=False):
    points = [p if isinstance(p, App.Vector) else V(*p) for p in poles]
    if knots is None:
        knots = [0.0, 1.0]
    if mults is None:
        mults = [degree + 1, degree + 1]
    if weights is None:
        weights = [1.0] * len(points)
    variants = (
        (points, list(mults), list(knots), bool(periodic), int(degree), list(weights), True),
        (points, list(mults), list(knots), bool(periodic), int(degree), list(weights)),
        (points, list(mults), list(knots), bool(periodic), int(degree)),
    )
    for args in variants:
        curve = Part.BSplineCurve()
        try:
            curve.buildFromPolesMultsKnots(*args)
            return curve
        except Exception:
            continue
    raise AssertionError("Не удалось построить тестовый B-сплайн.")


def cubic(poles):
    return bspline(poles, 3, [0, 1], [4, 4], [1, 1, 1, 1])


def rational_circle(radius=10, reverse=False):
    w = math.sqrt(2) / 2
    points = [(radius, 0), (radius, radius), (0, radius), (-radius, radius),
              (-radius, 0), (-radius, -radius), (0, -radius), (radius, -radius),
              (radius, 0)]
    weights = [1, w, 1, w, 1, w, 1, w, 1]
    if reverse:
        points = points[::-1]
        weights = weights[::-1]
    return bspline(points, 2, [0, 1, 2, 3, 4], [3, 2, 2, 2, 3], weights)


def rational_ellipse(a=20, b=3):
    w = math.sqrt(2) / 2
    points = [(a, 0), (a, b), (0, b), (-a, b), (-a, 0), (-a, -b), (0, -b), (a, -b), (a, 0)]
    weights = [1, w, 1, w, 1, w, 1, w, 1]
    return bspline(points, 2, [0, 1, 2, 3, 4], [3, 2, 2, 2, 3], weights)


def periodic_ellipse(a=20, b=12, count=10):
    points = [V(a * math.cos(2 * math.pi * i / count),
                 b * math.sin(2 * math.pi * i / count)) for i in range(count)]
    curve = Part.BSplineCurve()
    try:
        curve.interpolate(points, True, 1e-7)
    except TypeError:
        curve.interpolate(points, True)
    if not flag(curve, "isPeriodic"):
        raise AssertionError("Ожидался периодический B-сплайн.")
    return curve


def bezier_point(poles, u):
    mt = 1.0 - u
    return (poles[0] * mt ** 3 + poles[1] * (3 * mt * mt * u) +
            poles[2] * (3 * mt * u * u) + poles[3] * u ** 3)


def bezier_tangent(poles, u):
    mt = 1.0 - u
    direction = ((poles[1] - poles[0]) * (3 * mt * mt) +
                 (poles[2] - poles[1]) * (6 * mt * u) +
                 (poles[3] - poles[2]) * (3 * u * u))
    return direction.normalize()


def bezier_spec(poles):
    poles = [p if isinstance(p, App.Vector) else V(*p) for p in poles]
    return lambda u: bezier_point(poles, u), lambda u: bezier_tangent(poles, u)


def line_spec(a, b):
    a, b = V(*a), V(*b)
    direction = (b - a).normalize()
    return (lambda u: a + (b - a) * u), (lambda u: direction)


def arc_spec(center, radius, a0, a1):
    center = V(*center)
    sign = 1.0 if a1 >= a0 else -1.0

    def point(u):
        angle = a0 + (a1 - a0) * u
        return center + V(radius * math.cos(angle), radius * math.sin(angle), 0)

    def tangent(u):
        angle = a0 + (a1 - a0) * u
        return V(-math.sin(angle) * sign, math.cos(angle) * sign, 0)

    return point, tangent


def curve_spec(curve):
    first = getattr(curve, "FirstParameter", 0.0)
    last = getattr(curve, "LastParameter", 1.0)
    first = first() if callable(first) else first
    last = last() if callable(last) else last
    first, last = float(first), float(last)

    def point(u):
        p = curve.value(first + (last - first) * u)
        return V(p.x, p.y, p.z)

    def tangent(u):
        h = 1e-5
        u0 = max(first, first + (last - first) * u - h)
        u1 = min(last, first + (last - first) * u + h)
        p0 = curve.value(u0)
        p1 = curve.value(u1)
        return (V(p1.x, p1.y, p1.z) - V(p0.x, p0.y, p0.z)).normalize()

    return point, tangent


def bezier_length(poles, count=8192):
    poles = [p if isinstance(p, App.Vector) else V(*p) for p in poles]
    total = 0.0
    previous = bezier_point(poles, 0.0)
    for i in range(1, count + 1):
        current = bezier_point(poles, i / float(count))
        total += (current - previous).Length
        previous = current
    return total


def curve_length(curve, count=8192):
    first = getattr(curve, "FirstParameter", 0.0)
    last = getattr(curve, "LastParameter", 1.0)
    first = first() if callable(first) else first
    last = last() if callable(last) else last
    first, last = float(first), float(last)
    total = 0.0
    previous = curve.value(first)
    for i in range(1, count + 1):
        current = curve.value(first + (last - first) * i / float(count))
        total += (current - previous).Length
        previous = current
    return total


def boundary_offsets(side, thickness):
    if side == 'Left':
        return (0.0, thickness)
    if side == 'Right':
        return (-thickness, 0.0)
    if side == 'Symmetric':
        return (-thickness / 2.0, thickness / 2.0)
    raise AssertionError("Неизвестный режим: {}".format(side))


def closed_boundary_offsets(side, thickness, orientation):
    if side == 'Inside':
        return (0.0, thickness * orientation)
    if side == 'Outside':
        return (-thickness * orientation, 0.0)
    if side == 'Symmetric':
        return (-thickness / 2.0, thickness / 2.0)
    raise AssertionError("Неизвестный режим: {}".format(side))


def volume_tolerance(length, expected=None, boundary_tol=BOUNDARY_TOL):
    value = max(0.0001, 2.0 * float(length) * HEIGHT * boundary_tol)
    if expected is not None:
        value = max(value, abs(expected) * 1e-6)
    return value


def exact_tolerance(expected):
    return max(0.0001, abs(expected) * 1e-6)


def _distance_to_solid_edges(solid, point_value):
    z_cap = solid.BoundBox.ZMax
    edges = []
    for edge in solid.Edges:
        box = edge.BoundBox
        if abs(box.ZMin - z_cap) <= 1e-5 and abs(box.ZMax - z_cap) <= 1e-5:
            edges.append(edge)
    if not edges:
        edges = list(solid.Edges)
    vertex = Part.Vertex(point_value)
    best = float("inf")
    for edge in edges:
        try:
            result = vertex.distToShape(edge)
            dist = float(result[0]) if isinstance(result, (tuple, list)) else float(result)
        except Exception:
            continue
        if dist < best:
            best = dist
    return best


def _curve_orientation(curve):
    points = []
    first = getattr(curve, "FirstParameter", 0.0)
    last = getattr(curve, "LastParameter", 1.0)
    first = first() if callable(first) else first
    last = last() if callable(last) else last
    for i in range(64):
        p = curve.value(first + (last - first) * i / 64.0)
        points.append(V(p.x, p.y, p.z))
    area = 0.0
    for i, p in enumerate(points):
        q = points[(i + 1) % len(points)]
        area += p.x * q.y - q.x * p.y
    return 1 if area > 0 else -1


def _edit_sketch_pole(sketch, index, pole_number, point):
    values = list(sketch.Geometry)
    geometry = values[index]
    if not hasattr(geometry, "setPole"):
        raise AssertionError("Геометрия эскиза не поддерживает изменение полюса.")
    geometry.setPole(int(pole_number), V(*point))
    values[index] = geometry
    old_ids = [sketch.getGeometryId(i) for i in range(len(sketch.Geometry))]
    sketch.Geometry = values
    new_ids = [sketch.getGeometryId(i) for i in range(len(sketch.Geometry))]
    if new_ids != old_ids:
        setter = getattr(sketch, "setGeometryIds", None)
        if callable(setter):
            try:
                setter([(i, geo_id) for i, geo_id in enumerate(old_ids)])
            except Exception:
                pass


class Geometry(unittest.TestCase):
    def check(self, curves, side, volume, bounds=None):
        solid = build(profile(list(enumerate(curves))), side, 2, 5, False)
        self.assertTrue(solid.isValid())
        self.assertEqual(len(solid.Solids), 1)
        self.assertAlmostEqual(solid.Volume, volume, delta=max(.0001, volume * 1e-6))
        b = solid.BoundBox
        if bounds:
            for x, y in zip((b.XMin, b.YMin, b.XMax, b.YMax), bounds):
                self.assertAlmostEqual(x, y, places=5)
        return solid

    def test_line(self):
        for side, y in [('Left', 0), ('Right', -2), ('Symmetric', -1)]:
            self.check(lines((40, 0), (0, 0)), side, 400, (0, y, 40, y+2))

    def test_rectangle(self):
        self.check(rect(), 'Inside', 1120, (0, 0, 40, 20))
        self.check(lines((0,0),(0,20),(40,20),(40,0),(0,0)), 'Inside', 1120)
        self.check(rect(), 'Outside', 1280, (-2,-2,42,22))
        self.check(rect(), 'Symmetric', 1200, (-1,-1,41,21))

    def test_arc(self):
        arc = Part.ArcOfCircle(Part.Circle(V(), Z, 10), 0, math.pi/2)
        self.check([arc], 'Symmetric', 50*math.pi)

    def test_corner(self):
        chain = lines((0,0),(30,0),(30,20))
        for c in (chain, chain[::-1]):
            s = self.check(c, 'Left', 480)
            self.assertTrue(any((v.Point-V(28,2)).Length < 1e-6 for v in s.Vertexes))

    def test_open_return(self):
        chain = lines((0,0),(40,0),(40,-20),(25,-20))
        solid = self.check(chain, "Left", 790)
        self.assertEqual(len(solid.Faces), 10)
        self.assertTrue(all(isinstance(f.Surface, Part.Plane) for f in solid.Faces))

    def test_tangent(self):
        arc = Part.ArcOfCircle(Part.Circle(V(10,10), Z, 10), -math.pi/2, 0)
        self.check(lines((0,0),(10,0))+[arc], 'Symmetric', 100+50*math.pi)

    def test_circle(self):
        self.check([Part.Circle(V(), Z, 10)], 'Inside', 180*math.pi, (-10,-10,10,10))


class SplineGeometry(unittest.TestCase):
    def build_solid(self, curves, side, thickness=THICKNESS, height=HEIGHT,
                    reverse=False, anchor=""):
        p = profile(list(enumerate(curves)), anchor)
        solid = build(p, side, thickness, height, reverse)
        self.assertTrue(solid.isValid())
        self.assertEqual(len(solid.Solids), 1)
        return solid, p

    def check_normals(self, solid, specs, d_values, samples, tol=BOUNDARY_TOL):
        z_cap = solid.BoundBox.ZMax
        for (point_func, tangent_func), us in zip(specs, samples):
            for u in us:
                p = point_func(u)
                normal = Z.cross(tangent_func(u))
                for d in d_values:
                    expected = p + normal * d
                    expected = V(expected.x, expected.y, z_cap)
                    dist = _distance_to_solid_edges(solid, expected)
                    self.assertLessEqual(
                        dist, tol,
                        "Отклонение границы {:.6f} мм при u={} d={}".format(dist, u, d))

    def test_s01_straight_bspline(self):
        poles = [V(0, 0), V(40.0 / 3.0, 0), V(80.0 / 3.0, 0), V(40, 0)]
        curve = cubic(poles)
        self.assertIsInstance(curve, Part.BSplineCurve)
        spec = bezier_spec(poles)
        for side, y0, y1 in [('Left', 0, 2), ('Right', -2, 0), ('Symmetric', -1, 1)]:
            solid, p = self.build_solid([curve], side)
            self.assertFalse(p.closed)
            self.assertEqual(p.anchor, "0:0")
            self.assertAlmostEqual(solid.Volume, 400, delta=exact_tolerance(400))
            box = solid.BoundBox
            self.assertAlmostEqual(box.XMin, 0, places=5)
            self.assertAlmostEqual(box.XMax, 40, places=5)
            self.assertAlmostEqual(box.YMin, y0, places=5)
            self.assertAlmostEqual(box.YMax, y1, places=5)
            self.check_normals(solid, [spec], boundary_offsets(side, THICKNESS),
                               [[0.0, 0.5, 1.0]], tol=EXACT_TOL)

    def test_s02_s_curve(self):
        poles = [V(0, 0), V(12, 8), V(28, -8), V(40, 0)]
        curve = cubic(poles)
        spec = bezier_spec(poles)
        length = bezier_length(poles)
        expected = length * THICKNESS * HEIGHT
        tolerance = volume_tolerance(length, expected)
        us = [0.0, 0.12, 0.25, 0.4, 0.5, 0.6, 0.75, 0.88, 1.0]
        for side in ('Left', 'Right', 'Symmetric'):
            solid, p = self.build_solid([curve], side)
            self.assertFalse(p.closed)
            self.assertEqual(p.anchor, "0:0")
            first = p.parts[0]
            self.assertLess((first.a - V(0, 0)).Length, 1e-6)
            self.assertLess((first.b - V(40, 0)).Length, 1e-6)
            self.assertGreater(first.tangent(first.a).dot(bezier_tangent(poles, 0.0)), 1 - 1e-6)
            self.assertAlmostEqual(solid.Volume, expected, delta=tolerance)
            self.check_normals(solid, [spec], boundary_offsets(side, THICKNESS), [us])
        solid_rev, _ = self.build_solid([curve], 'Symmetric', reverse=True)
        self.assertAlmostEqual(solid_rev.Volume, expected, delta=tolerance)
        self.assertAlmostEqual(solid_rev.BoundBox.ZMin, -HEIGHT, places=5)
        self.assertAlmostEqual(solid_rev.BoundBox.ZMax, 0, places=5)

    def test_s03_rational_circle(self):
        for reverse in (False, True):
            curve = rational_circle(10, reverse=reverse)
            self.assertIsInstance(curve, Part.BSplineCurve)
            self.assertNotIsInstance(curve, Part.Circle)
            self.assertTrue(flag(curve, "isRational"))
            cases = [
                ('Inside', 180 * math.pi, 10.0, 8.0),
                ('Outside', 220 * math.pi, 12.0, 10.0),
                ('Symmetric', 200 * math.pi, 11.0, 9.0),
            ]
            for side, expected, outer_radius, inner_radius in cases:
                solid, p = self.build_solid([curve], side)
                self.assertTrue(p.closed)
                self.assertAlmostEqual(solid.Volume, expected, delta=exact_tolerance(expected))
                box = solid.BoundBox
                self.assertAlmostEqual(box.XMin, -outer_radius, places=5)
                self.assertAlmostEqual(box.XMax, outer_radius, places=5)
                self.assertAlmostEqual(box.YMin, -outer_radius, places=5)
                self.assertAlmostEqual(box.YMax, outer_radius, places=5)
                z_cap = box.ZMax
                for angle in (0.0, 0.6, 1.7, 2.9, 4.1, 5.4):
                    for radius in (outer_radius, inner_radius):
                        point_value = V(radius * math.cos(angle), radius * math.sin(angle), z_cap)
                        self.assertLessEqual(_distance_to_solid_edges(solid, point_value),
                                             EXACT_TOL)

    def test_s04_periodic_spline(self):
        curve = periodic_ellipse()
        self.assertIsInstance(curve, Part.BSplineCurve)
        self.assertTrue(flag(curve, "isPeriodic"))
        length = curve_length(curve)
        spec = curve_spec(curve)
        orientation = _curve_orientation(curve)
        expected_by_side = {
            'Inside': HEIGHT * (THICKNESS * length - math.pi * THICKNESS * THICKNESS),
            'Outside': HEIGHT * (THICKNESS * length + math.pi * THICKNESS * THICKNESS),
            'Symmetric': HEIGHT * THICKNESS * length,
        }
        us = [0.0, 0.06, 0.15, 0.28, 0.42, 0.56, 0.7, 0.84, 0.94]
        for side, expected in expected_by_side.items():
            solid, p = self.build_solid([curve], side)
            self.assertTrue(p.closed)
            self.assertEqual(p.anchor, "")
            self.assertAlmostEqual(solid.Volume, expected,
                                   delta=volume_tolerance(length, expected))
            self.check_normals(solid, [spec],
                               closed_boundary_offsets(side, THICKNESS, orientation), [us])
            for face in solid.Faces:
                if isinstance(face.Surface, Part.Plane):
                    normal = face.normalAt(0, 0)
                    self.assertGreater(abs(normal.z), 0.9)

    def test_s05_mixed_chain(self):
        angular_poles = [V(10, 0), V(14, 5), V(20, 5), V(20, 10)]
        angular = [
            Part.LineSegment(V(0, 0), V(10, 0)),
            cubic(angular_poles),
            Part.ArcOfCircle(Part.Circle(V(10, 10), Z, 10), 0, math.pi / 2),
        ]
        specs = [line_spec((0, 0), (10, 0)), bezier_spec(angular_poles),
                 arc_spec((10, 10), 10, 0, math.pi / 2)]
        samples = [[0.3, 0.5, 0.7], [0.3, 0.5, 0.7], [0.3, 0.5, 0.7]]
        volumes = []
        for side in ('Left', 'Right', 'Symmetric'):
            solid, _ = self.build_solid(angular, side)
            volumes.append(solid.Volume)
            self.check_normals(solid, specs, boundary_offsets(side, THICKNESS), samples)
        base_volume = volumes[0]
        base_box = self.build_solid(angular, 'Left')[0].BoundBox
        tolerance = volume_tolerance(10.0 + bezier_length(angular_poles) + math.pi * 10 / 2.0)
        for permutation in ([2, 0, 1], [1, 2, 0]):
            items = [(i, angular[i]) for i in permutation]
            solid = build(profile(items), 'Left', THICKNESS, HEIGHT, False)
            self.assertTrue(solid.isValid())
            self.assertAlmostEqual(solid.Volume, base_volume, delta=tolerance)
        reversed_line = [Part.LineSegment(V(10, 0), V(0, 0)), angular[1], angular[2]]
        reversed_spline = [angular[0], cubic(list(reversed(angular_poles))), angular[2]]
        for curves in (reversed_line, reversed_spline):
            solid, _ = self.build_solid(curves, 'Left')
            self.assertAlmostEqual(solid.Volume, base_volume, delta=tolerance)
            self.assertAlmostEqual(solid.BoundBox.XMin, base_box.XMin, places=3)
            self.assertAlmostEqual(solid.BoundBox.YMax, base_box.YMax, places=3)

        tangent_poles = [V(10, 0), V(15, 0), V(20, 0), V(20, 10)]
        tangent = [
            Part.LineSegment(V(0, 0), V(10, 0)),
            cubic(tangent_poles),
            Part.ArcOfCircle(Part.Circle(V(10, 10), Z, 10), 0, math.pi / 2),
        ]
        tangent_specs = [line_spec((0, 0), (10, 0)), bezier_spec(tangent_poles),
                         arc_spec((10, 10), 10, 0, math.pi / 2)]
        tangent_samples = [[0.3, 0.5, 1.0], [0.0, 0.3, 0.5, 1.0], [0.0, 0.3, 0.5, 1.0]]
        for side in ('Left', 'Right', 'Symmetric'):
            solid, _ = self.build_solid(tangent, side)
            self.check_normals(solid, tangent_specs, boundary_offsets(side, THICKNESS),
                               tangent_samples)

    def test_s06_errors_and_recovery(self):
        bowtie = Part.BSplineCurve()
        bowtie_points = [V(0, 0), V(20, 10), V(0, 10), V(20, 0),
                         V(20, -5), V(0, -5)]
        try:
            bowtie.interpolate(bowtie_points, True, 1e-7)
        except TypeError:
            bowtie.interpolate(bowtie_points, True)
        with self.assertRaises(ValueError):
            profile([(0, bowtie)])

        ellipse = rational_ellipse(20, 3)
        with self.assertRaises(ValueError):
            build(profile([(0, ellipse)]), 'Inside', 2, HEIGHT, False)
        recovered = build(profile([(0, ellipse)]), 'Inside', 0.2, HEIGHT, False)
        self.assertTrue(recovered.isValid())
        self.assertEqual(len(recovered.Solids), 1)
        self.assertGreater(recovered.Volume, 0)

        first = cubic([V(0, 0), V(5, 0), V(10, 0), V(15, 0)])
        second = cubic([V(0, 20), V(5, 20), V(10, 20), V(15, 20)])
        with self.assertRaises(ValueError):
            profile([(0, first), (1, second)])

        branch_line = Part.LineSegment(V(0, 0), V(10, 0))
        branch_one = cubic([V(10, 0), V(13, 0), V(17, 0), V(20, 0)])
        branch_two = cubic([V(10, 0), V(10, 3), V(10, 7), V(10, 10)])
        with self.assertRaises(ValueError):
            profile([(0, branch_line), (1, branch_one), (2, branch_two)])
        fixed_branch = build(profile([(0, branch_line), (1, branch_one)]), 'Symmetric',
                             THICKNESS, HEIGHT, False)
        self.assertTrue(fixed_branch.isValid())

        curve = cubic([V(0, 0), V(10, 0), V(20, 0), V(30, 0)])
        p = profile([(0, curve)])
        old_anchor = p.anchor
        with self.assertRaises(ValueError):
            profile([(1, curve)], old_anchor)
        reset = build(profile([(1, curve)]), 'Left', THICKNESS, HEIGHT, False)
        self.assertTrue(reset.isValid())


from thinfeature.feature import create, read


class Body(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument()
        self.addCleanup(App.closeDocument, self.doc.Name)
        self.body = self.doc.addObject('PartDesign::Body', 'Body')

    def sketch(self, curves, z=0):
        s = self.body.newObject('Sketcher::SketchObject', 'Sketch')
        s.addGeometry(curves)
        s.Placement = App.Placement(V(0,0,z), App.Rotation())
        self.doc.recompute()
        return s

    def base(self):
        box = self.body.newObject('PartDesign::AdditiveBox', 'Box')
        box.Length, box.Width, box.Height = 60, 40, 3
        box.Placement = App.Placement(V(-10,-10,0), App.Rotation())
        self.doc.recompute()
        return box

    def volume(self, o, expected):
        self.doc.recompute()
        self.assertTrue(o.isValid(), o.State)
        self.assertTrue(o.Shape.isValid())
        self.assertEqual(len(o.Shape.Solids), 1)
        self.assertAlmostEqual(o.Shape.Volume, expected, delta=expected*1e-6)

    def test_join(self):
        box = self.base()
        s = self.sketch(rect())
        s.AttachmentSupport = [(box, ('Face6',))]
        s.MapMode = 'FlatFace'
        self.doc.recompute()
        self.assertAlmostEqual(s.Placement.Base.z, 3)
        o = create(self.body, s, '', 'Inside')
        self.assertEqual(o.BaseFeature, box)
        self.volume(o, 8320)
        s.deleteAllGeometry()
        s.addGeometry(rect(50))
        self.volume(o, 8520)

    def test_anchor(self):
        s = self.sketch(lines((0,0),(40,0)))
        s.addGeometry(Part.LineSegment(V(0,1), V(2,1)), True)
        anchor = read(s).anchor
        o = create(self.body, s, anchor, 'Left')
        self.volume(o, 400)
        s.addConstraint(Sketcher.Constraint('DistanceX',0,-40.0))
        self.volume(o, 400)
        self.assertEqual(read(s,anchor).anchor, anchor)
        self.assertAlmostEqual(o.Shape.BoundBox.YMin,-2)
        s.deleteAllGeometry()
        s.addGeometry(lines((0,0),(40,0)))
        with self.assertRaises(ValueError):
            read(s,anchor)

    def test_placement(self):
        s = self.sketch(lines((0,0),(40,0)))
        s.Placement = App.Placement(V(12,0,0), App.Rotation(Z,V(1,0,0)))
        o = create(self.body, s, read(s).anchor, 'Left', reverse=True)
        self.volume(o, 400)
        self.assertAlmostEqual(o.Shape.BoundBox.XMin, 7)
        self.assertAlmostEqual(o.Shape.BoundBox.XMax, 12)
        self.body.Placement = App.Placement(V(20,0,0), App.Rotation())
        self.doc.recompute()
        self.assertAlmostEqual(self.body.Shape.BoundBox.XMin, 27)

    def test_repair(self):
        s = self.sketch([Part.Circle(V(),Z,5)])
        o = create(self.body, s, '', 'Inside', 5)
        self.doc.recompute()
        self.assertFalse(o.isValid())
        o.Thickness = 1
        self.volume(o, 45*math.pi)
        o.Height = 0
        self.doc.recompute()
        self.assertFalse(o.isValid())
        self.assertTrue(o.Shape.isNull())

    def test_invalid(self):
        for curves in (lines((0,0),(1,0))+lines((2,0),(3,0)),
                       lines((0,0),(1,0),(2,0))+lines((1,0),(1,1)),
                       lines((0,0),(5,5),(0,5),(5,0),(0,0))):
            with self.assertRaises(ValueError):
                profile(list(enumerate(curves)))
        box = self.base()
        s = self.sketch(rect(), 5)
        o = create(self.body, s, '', 'Inside')
        self.doc.recompute()
        self.assertFalse(o.isValid())
        self.assertAlmostEqual(box.Shape.Volume, 7200)

    def test_s07_sketch_pole_edit(self):
        curve = cubic([(0, 0), (10, 0), (20, 0), (30, 0)])
        s = self.sketch([curve])
        p = read(s)
        self.assertFalse(p.closed)
        anchor = p.anchor
        self.assertEqual(anchor, "{}:0".format(s.getGeometryId(0)))
        o = create(self.body, s, anchor, 'Left')
        self.volume(o, 300)
        old_volume = o.Shape.Volume
        old_box = o.Shape.BoundBox
        geo_id = s.getGeometryId(0)
        _edit_sketch_pole(s, 0, 2, (10, 10))
        self.doc.recompute()
        self.assertEqual(s.getGeometryId(0), geo_id)
        self.assertTrue(o.isValid())
        self.assertTrue(o.Shape.isValid())
        self.assertEqual(len(o.Shape.Solids), 1)
        self.assertEqual(o.Side, 'Left')
        self.assertEqual(o.StartAnchor, anchor)
        self.assertEqual(read(s, anchor).anchor, anchor)
        self.assertGreater(o.Shape.Volume, old_volume + 0.1)
        self.assertAlmostEqual(o.Shape.BoundBox.YMin, 0.0, delta=1e-4)
        self.assertGreater(o.Shape.BoundBox.YMax, old_box.YMax)

if __name__ == '__main__':
    unittest.main(verbosity=2)
```
