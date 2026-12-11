<script setup lang="ts">
defineProps<{ modelValue: boolean; label: string; description: string; color: string }>();
defineEmits<{ 'update:modelValue': [value: boolean] }>();
</script>

<template>
  <label :class="['layer-control', { 'layer-control--active': modelValue }]" :style="{ '--layer-color': color }">
    <input type="checkbox" :checked="modelValue" :aria-label="label" @change="$emit('update:modelValue', ($event.target as HTMLInputElement).checked)" />
    <span class="layer-control__color" aria-hidden="true"></span>
    <span class="layer-control__text"><strong>{{ label }}</strong><small>{{ description }}</small></span>
    <span class="layer-control__switch" aria-hidden="true"></span>
  </label>
</template>
