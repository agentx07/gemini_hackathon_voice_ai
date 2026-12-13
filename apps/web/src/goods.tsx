const GOODS = ["rice", "dal", "oil", "soap"] as const;

export function goodsKey(name: string) {
  const text = name.toLowerCase();
  return GOODS.find((item) => text.includes(item)) ?? "rice";
}

export function GoodsPhoto({ name }: { name: string }) {
  const key = goodsKey(name);
  return <img className="goods" src={`/photos/${key}.png`} alt="" />;
}

export function GoodsStrip() {
  return (
    <div className="goods-row" aria-hidden="true">
      {GOODS.map((item) => (
        <img key={item} src={`/photos/${item}.png`} alt="" />
      ))}
    </div>
  );
}
