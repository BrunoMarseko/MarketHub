-- MarketHub catalogue and seller runtime privileges.
BEGIN;

DO $$
BEGIN
    IF current_database() NOT IN ('markethub','markethub_hardening')
       OR current_user <> 'markethub_user' THEN
        RAISE EXCEPTION 'Unexpected database or administrator';
    END IF;
END $$;

-- Store creation and profile management.
GRANT INSERT (
    owner_id,
    store_name,
    slug,
    description,
    logo_url,
    currency_code
) ON public.stores TO markethub_app;

GRANT UPDATE (
    store_name,
    slug,
    description,
    logo_url
) ON public.stores TO markethub_app;

-- Product creation and editing.
GRANT INSERT (
    store_id,
    category_id,
    name,
    description,
    name_zh_tw,
    description_zh_tw,
    brand
) ON public.products TO markethub_app;

GRANT UPDATE (
    category_id,
    name,
    description,
    name_zh_tw,
    description_zh_tw,
    brand,
    status
) ON public.products TO markethub_app;

-- Product variant management.
GRANT INSERT (
    product_id,
    sku,
    variant_name,
    attributes,
    price,
    is_active
) ON public.product_variants TO markethub_app;

GRANT UPDATE (
    sku,
    variant_name,
    attributes,
    price,
    is_active
) ON public.product_variants TO markethub_app;

-- Inventory initialization by the existing trigger.
GRANT INSERT (variant_id)
ON public.inventory TO markethub_app;

-- Public catalogue image retrieval.
GRANT SELECT ON public.product_images
TO markethub_app;

GRANT EXECUTE ON FUNCTION public.adjust_inventory(
    bigint, integer, text, bigint, text
) TO markethub_app;

COMMIT;