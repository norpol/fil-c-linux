/*
 * Copyright (c) 2024-2025 Epic Games, Inc. All Rights Reserved.
 * Copyright (c) 2026 Filip Pizlo. All Rights Reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions
 * are met:
 * 1. Redistributions of source code must retain the above copyright
 *    notice, this list of conditions and the following disclaimer.
 * 2. Redistributions in binary form must reproduce the above copyright
 *    notice, this list of conditions and the following disclaimer in the
 *    documentation and/or other materials provided with the distribution.
 *
 * THIS SOFTWARE IS PROVIDED BY FILIP PIZLO ``AS IS'' AND ANY
 * EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
 * IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
 * PURPOSE ARE DISCLAIMED.  IN NO EVENT SHALL FILIP PIZLO OR
 * CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
 * EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
 * PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
 * PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY
 * OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
 * (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
 * OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE. 
 */
/* From Fil-C v0.682 libpas/src/libpas/fugc.h, lines 96–144. */
enum fugc_mark_fast_result {
    fugc_mark_fast_already_marked,
    fugc_mark_fast_marked_leaf,
    fugc_mark_fast_marked_and_need_slow_path
};

typedef enum fugc_mark_fast_result fugc_mark_fast_result;

static PAS_ALWAYS_INLINE fugc_mark_fast_result fugc_mark_fast(filc_object* object)
{
    static const bool verbose = false;
    if (verbose)
        pas_log("Marking object %p\n", object);
    if (!object)
        return fugc_mark_fast_already_marked;
    uintptr_t aux = object->aux;
    filc_object_flags flags = filc_aux_get_flags(aux);
    if ((flags & FILC_OBJECT_FLAG_GLOBAL))
        return fugc_mark_fast_already_marked;
    void* mark_base = filc_object_mark_base_with_flags(object, flags);
    if (verbose)
        pas_log("for object %p mark_base = %p\n", object, mark_base);
    if (!verse_heap_set_is_marked_relaxed(mark_base, true))
        return fugc_mark_fast_already_marked;
    if (filc_aux_get_ptr(aux) || (flags & (FILC_OBJECT_FLAGS_SPECIAL_MASK |
                                           FILC_OBJECT_FLAG_WEAK_KEY)))
        return fugc_mark_fast_marked_and_need_slow_path;
    return fugc_mark_fast_marked_leaf;
}

static PAS_ALWAYS_INLINE void fugc_mark_slow(filc_mark_stack* mark_stack, filc_object* object)
{
    filc_mark_stack_push(mark_stack, object);
}

static PAS_ALWAYS_INLINE bool fugc_mark(filc_mark_stack* mark_stack, filc_object* object)
{
    switch (fugc_mark_fast(object)) {
    case fugc_mark_fast_already_marked:
        return false;
    case fugc_mark_fast_marked_leaf:
        return true;
    case fugc_mark_fast_marked_and_need_slow_path:
        fugc_mark_slow(mark_stack, object);
        return true;
    }
    PAS_ASSERT(!"Should not be reached.");
    return false;
}
